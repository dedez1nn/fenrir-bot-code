![Fenrir](docs/img/banner.png)

<h1 align="center">Fenrir</h1>

<p align="center">Stack completa para Discord: <b>bot</b>, <b>API administrativa</b> e <b>PostgreSQL</b>.<br>Economia, guildas, aventuras, moderação, integrações e premium via Mercado Pago.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img src="https://img.shields.io/badge/discord.py-bot-5865F2?logo=discord&logoColor=white">
  <img src="https://img.shields.io/badge/FastAPI-admin-009688?logo=fastapi&logoColor=white">
  <img src="https://img.shields.io/badge/PostgreSQL-asyncpg-4169E1?logo=postgresql&logoColor=white">
  <img src="https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white">
  <img src="https://img.shields.io/badge/testes-162%20passando-2EA44F?logo=pytest&logoColor=white">
</p>

<table><tr>
<td width="50%"><img src="docs/img/matchup.png" alt="Imagem de matchup de League of Legends gerada pelo bot"></td>
<td width="50%"><img src="docs/img/counters.png" alt="Imagem de counters gerada pelo bot"></td>
</tr><tr>
<td align="center"><sub>Matchup de LoL desenhado pelo bot</sub></td>
<td align="center"><sub>Counters de um campeão</sub></td>
</tr></table>

## Funcionalidades

| Área | O que tem |
|---|---|
| **Economia e progressão** | FenrirCoins, daily com sequência, rankings, XP por mensagem, voz e aventura, loja com cooldown por item |
| **Guildas e aventuras** | Banco, nível, alianças e raids; uma aventura ativa por usuário |
| **Moderação** | Antispam e antinuke configuráveis, bloqueio de convites, remoção de bots não autorizados, tickets |
| **Integrações** | Riot Games (matchups, runas e counters em imagem), Steam, GNews |
| **Premium** | Ativação por pagamento no Mercado Pago, com webhook |

## Arquitetura

```
Discord ◀──▶ bot (discord.py) ──┐
                                ├──▶ PostgreSQL ◀── API admin (FastAPI) ◀── painel
         pg_notify('fenrir_cache') ◀────────────────┘   (invalida cache sem reiniciar o bot)
```

- O bot e a API conversam pelo banco. Depois de uma alteração, a API avisa o bot com `pg_notify` e o cache é recarregado na hora.
- Sem `DATABASE_URL` ou com o banco fora do ar, o bot continua funcionando em modo legado com JSON.

```
main.py           bot
api/main.py       API administrativa
db/               pool, migrações e cache de server_config
repositories/     acesso assíncrono às tabelas
cogs/ services/   comandos e integrações
```

## Rodando

```bash
cp .env.example .env
docker compose up --build        # postgres + bot + api
```

<details>
<summary>Sem Docker</summary>

```bash
pip install -r requirements.txt -r api/requirements.txt
docker compose up -d postgres
python -m scripts.db_setup       # migrações e importação dos JSONs
python main.py
```
</details>

<details>
<summary>Variáveis de ambiente</summary>

| Grupo | Variáveis |
|---|---|
| Bot | `TOKEN`, `ACCESS_TOKEN` (Mercado Pago), `GUILD_ID`, `LOG_LEVEL`, `ENVIRONMENT` |
| Banco | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL` |
| API admin | `API_PORT`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`, `JWT_SECRET`, `ADMIN_ROLE_IDS`, `MP_WEBHOOK_SECRET`, `CORS_ORIGINS` |
| Integrações | `RIOT_API_KEY`, `RIOT_REGION`, `STEAM_API_KEY`, `GNEWS_API_KEY` |

Valores padrão comentados em `.env.example`.
</details>

## API administrativa

`/health` · `/auth/*` · `/webhooks/mercadopago` · `/config/{guild_id}` · `/items` · `/users` · `/antispam/config/{guild_id}` · `/antispam/audit/{guild_id}` · `/antinuke/config/{guild_id}`

## Testes

```bash
pytest
```

Histórico da migração para PostgreSQL em [`MIGRATION.md`](MIGRATION.md) e plano da migração para MongoDB em [`MONGO_MIGRATION.md`](MONGO_MIGRATION.md).
