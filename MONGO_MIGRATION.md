# MONGO_MIGRATION.md — Migração Postgres → MongoDB

Plano faseado para migrar **todo o backend de dados do fenrir** de PostgreSQL
(asyncpg) para MongoDB (Motor), unificando com a stack que a Copa já usa
(`services/db.py`).

> **Status:** planejamento. Nenhuma fase iniciada.
> **Convenção:** este doc espelha o `MIGRATION.md` (que documentou a migração
> JSON → Postgres). Cada fase tem tarefas concretas, arquivos afetados e um
> critério de conclusão verificável.

---

## 1. Objetivo

Ter **um único banco** (MongoDB) para o bot fundido, eliminando a dependência do
Postgres. Hoje o bot precisa de **Postgres E Mongo**; o alvo é **só Mongo**.

O gatilho foi mover 2 configs (`premium_payment_category_id`,
`premium_log_channel_id`) para o Mongo — mas como `bot.config` é a linha do
`server_config` do Postgres, mover campos isolados fragmentaria a config. A
decisão foi migrar **tudo**.

---

## 2. Estado atual (inventário)

| Camada | Conteúdo |
|---|---|
| **Tabelas (19)** | `server_config`, `global_config`, `server_feature_config`, `users`, `items`, `cooldowns`, `guilds`, `guild_members`, `guild_invites`, `guild_alliances`, `guild_raids`, `adventures`, `antispam_config`, `antispam_users`, `antispam_whitelist`, `antispam_audit`, `antinuke_config`, `premium_catalog`, `config_audit_log` |
| **`db/` core** | `pool.py`, `config.py`, `feature_config.py`, `global_config.py`, `migrate.py`, `validators.py` + 13 migrations SQL (~483 linhas) |
| **`repositories/` (7)** | `users`, `items`, `cooldowns`, `guilds`, `adventures`, `premium` |
| **Painel `api/`** | `api/db.py` + 11 routers FastAPI (`config`, `users`, `items`, `premium`, `antispam`, `antinuke`, `features`, `server`, `global_config`, `webhooks`, `auth`) |
| **Arquivos que tocam PG direto** | **44** |
| **Invalidação de cache** | `pg_notify`/`LISTEN` em `main.py` + 6 routers + `config_bot.py` |
| **Base Mongo já existente** | `services/db.py` (Motor) — usada pela Copa; reaproveitável |
| **Fallback legado** | Cogs em dual-mode (`self.use_db`) caem para `data/*.json` quando `bot.db is None` |

---

## 3. Decisões de arquitetura

Projetadas para **MongoDB standalone (1 nó)** — o menor denominador comum, já
que o deploy é um template do Discloud e a topologia não é garantida como replica
set. Tudo aqui funciona também em replica set/Atlas.

### 3.1 Invalidação de cache (substitui `pg_notify` / `LISTEN`)
- **Capped collection + tailable cursor.** O bot abre um cursor _tailable_ numa
  collection capped `cache_events`; a API (ou o próprio bot) insere docs
  `{kind, id, ts}`. O bot reage em ~tempo real. **Funciona em standalone**
  (não exige change streams / replica set).
- Contrato de eventos preservado: `user`, `premium`, `config`, `antispam`,
  `antinuke`, `feature` — os mesmos payloads de hoje.
- Fallback: se o cursor cair, o TTL de cache (`server_config_ttl_s`, hoje 300s)
  garante convergência eventual.

### 3.2 Atomicidade (substitui `UPDATE ... SET x = x - $` e transações multi-tabela)
- **Single-doc atômico** via `findOneAndUpdate` + `$inc`/`$set`/`$pull`/`$push`.
  Cobre coins, XP, banco de guild, cooldowns.
- **Guild como documento único**: `guild_members`, `guild_invites`,
  `guild_alliances`, `guild_raids` viram **subdocumentos embutidos** no doc da
  guild. Isso torna operações de guild atômicas em **um** documento — elimina a
  necessidade de transação multi-doc (que exigiria replica set) e simplifica o
  padrão rebuild/sync atual.
- Onde uma escrita cruza dois documentos (raro), usar operações idempotentes +
  reconciliação, não transação.

### 3.3 Modelagem de coleções
| Postgres | MongoDB | Chave / notas |
|---|---|---|
| `server_config` | `server_config` | `_id = guild_id` (1 doc por guild) |
| `global_config` | `global_config` | doc único `_id = "global"` |
| `server_feature_config` | `feature_config` | `_id = "{guild_id}:{feature}"` |
| `users` | `users` | `_id = user_id`; `$inc` atômico p/ coins/xp |
| `items` | `items` | `_id = ObjectId`; índice em `posicao` |
| `cooldowns` | `cooldowns` | `_id = "{user_id}:{item_id}"` + índice TTL em `expira_em` |
| `guilds` (+4 tabelas) | `guilds` | `_id = guild_key`; membros/convites/alianças/raids **embutidos** |
| `adventures` | `adventures` | `_id = user_id`; índice TTL opcional |
| `antispam_config` / `antinuke_config` | `moderation_config` | `_id = "{guild_id}:{antispam|antinuke}"`, `config` JSON |
| `antispam_users` / `antispam_whitelist` / `antispam_audit` | `antispam_*` | conforme uso do `pg_storage.py` |
| `premium_catalog` | `premium_catalog` | `_id = plan_key` |
| `config_audit_log` | `config_audit_log` | append-only; índice em `guild_id, ts` |
| `schema_migrations` | *(removido)* | Mongo não usa migrations SQL; ver 3.4 |

### 3.4 Schema / seed (substitui `db/migrations/*.sql`)
- Mongo é schemaless → sem DDL. Um módulo `db/mongo_setup.py` cria **índices** e
  faz **seed idempotente** (server_config default, premium_catalog, global_config)
  no boot, equivalente a `apply_migrations` + os seeds das migrations 002/006/007/009/013.
- `db/validators.py` é **puro** (recebe dict) → **reaproveitado sem mudança**.

### 3.5 Dados existentes
- **A definir na Fase 6** conforme houver dado de produção:
  - Sem dado crítico → seed a partir de `data/*.json` + seeds das migrations.
  - Com dado vivo (coins/XP/guilds reais) → migrador único PG→Mongo.
- Manter `data/*.json` como fallback continua possível (dual-mode preservado).

---

## 4. Fases

### Fase 0 — Fundação Mongo
**Objetivo:** camada de acesso Mongo reutilizável, espelhando `db/pool.py`.
- [ ] `db/mongo.py` — `init_client()` (reusa/upgrada `services/db.py`), `get_db()`, helpers de coleção. Tolerante a falha (retorna `None` → dual-mode JSON, igual hoje).
- [ ] `db/mongo_setup.py` — criação de índices + seed idempotente.
- [ ] `cache_events` capped collection + util de publish/subscribe (tailable).
- **Concluído quando:** bot sobe conectando no Mongo, cria índices, e um teste publica/consome um evento de cache.

### Fase 1 — Config core ⭐ (entrega o pedido original)
**Objetivo:** `bot.config` passa a ler do Mongo. Todos os canais/cargos
(incluindo os 2 campos premium) viram Mongo.
- [ ] Portar `db/config.py` (`ServerConfig`, `load_server_config`, `refresh_server_config`) para a coleção `server_config`.
- [ ] Portar `db/global_config.py` e `db/feature_config.py`.
- [ ] Trocar `main.py` `_init_database` → init Mongo; `_start_cache_listener` → tailable cursor em `cache_events`.
- [ ] `config_bot.py` e helpers de save → escrever no Mongo + publicar evento `config:{guild}`.
- [ ] Seed do `server_config` default a partir dos valores das migrations 002/006/007/013.
- **Concluído quando:** `/config-*` grava no Mongo, `bot.config` reflete, e a suíte de config passa.

### Fase 2 — Hot path (economia)
**Objetivo:** users, cooldowns, items, premium_catalog no Mongo.
- [ ] Portar `repositories/users.py` (coins/xp/premium/daily/ranking) com `$inc` atômico.
- [ ] Portar `repositories/cooldowns.py` (índice TTL), `repositories/items.py`, `repositories/premium.py`.
- [ ] Ajustar cogs consumidores (`fenrir_coins`, `xp`, `loja`, `cooldown`, `pix`) — só a troca de backend; lógica `self.use_db` intacta.
- **Concluído quando:** testes de economia/xp/loja/cooldown passam contra Mongo.

### Fase 3 — Guilds + adventures
**Objetivo:** guild como documento único + adventures.
- [ ] Redesenhar `repositories/guilds.py`: doc único por guild com subdocs embutidos; ops atômicas (`add_banco_atomic`, `sub_banco_atomic`, `remove_xp_atomic`) via `$inc` + guardas.
- [ ] Portar `repositories/adventures.py` (`_id = user_id`, TTL).
- [ ] Ajustar `guild.py`, `guild_2.py`, `aventurar.py`.
- **Concluído quando:** testes de guild/aventura passam; ciclo de raid/aliança funciona.

### Fase 4 — Moderação (antispam / antinuke)
- [ ] Portar `cogs/antispam/pg_storage.py` → `mongo_storage.py` (users/whitelist/audit).
- [ ] Portar loaders de `antispam/config.py` e `antinuke/config.py` para `moderation_config`.
- [ ] `reload_config_from_db()` continua igual; muda só o backend.
- **Concluído quando:** testes de antispam/antinuke passam; audit registra no Mongo.

### Fase 5 — Painel FastAPI
- [ ] Portar `api/db.py` (pool asyncpg → cliente Motor).
- [ ] Portar 11 routers para queries Mongo.
- [ ] Substituir `pg_notify` dos routers por insert em `cache_events`.
- [ ] `require_admin`/OAuth intactos.
- **Concluído quando:** endpoints CRUD respondem do Mongo e emitem eventos que o bot consome.

### Fase 6 — Migração de dados + cutover + limpeza
- [ ] Migrador único (PG→Mongo **ou** seed via JSON, conforme 3.5).
- [ ] Remover `asyncpg`, `db/pool.py`, `db/migrate.py`, `db/migrations/`, `schema_migrations`.
- [ ] Atualizar `requirements.txt` (- asyncpg), `docker-compose.yml` (- serviço postgres), `.env.example`/`.env` (- `DATABASE_URL`/`POSTGRES_*`), `CLAUDE.md`, `MIGRATION.md`.
- [ ] Remover `pg_storage.py` e resquícios PG.
- **Concluído quando:** `grep -rl asyncpg` vazio, bot e painel sobem só com Mongo, suíte 100% verde.

---

## 5. Riscos & mitigação
| Risco | Mitigação |
|---|---|
| Standalone sem change streams | Tailable cursor em capped collection (3.1) |
| Sem transações multi-doc | Guild como doc único (3.2); ops idempotentes |
| Regressão em economia (dinheiro real) | Fase 2 isolada + testes; `$inc` atômico; dual-mode JSON mantém rede de segurança |
| Perda de dados no cutover | Fase 6 com migrador validado + backup do PG antes |
| Painel quebrar o contrato de cache | Manter os mesmos payloads de evento (`config:`, `user:`, ...) |

## 6. Rollback
- Cada fase é um commit isolado; dual-mode JSON permanece até a Fase 6.
- Até o cutover (Fase 6), o Postgres continua existindo → rollback = reverter os commits da fase e reapontar o backend.

## 7. Ordem recomendada
**Fase 0 → 1** primeiro (de-risca o padrão e entrega o pedido original), revisar,
depois 2 → 3 → 4 → 5, e **6 por último** (cutover só quando tudo estiver verde).

---

## 8. Definições pendentes (bloqueiam Fase 6, não a Fase 1)
- [ ] Topologia real do Mongo do Discloud (standalone assumido; confirmar se é replica set — libera change streams/transações, mas o design não depende disso).
- [ ] Há dado de produção no Postgres a preservar? (define seed-via-JSON vs migrador PG→Mongo).
