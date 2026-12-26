# MLB 15: The Show (BCUS00236) — Local Online Server

Servidor local loopback completo para **Diamond Dynasty (DD)** solo/local no MLB 15 (`BCUS00236`), adaptado ao protocolo real do PS3 (HTTP/1.1 XML REST + 989FLS TCP).

## Diferença Arquitetural: PS4 (`show20-pc`+) vs PS3 (`MLB 15`)

| Aspecto | Show 20–26 (PS4/PS5) | MLB 15: The Show (PS3 `BCUS00236`) |
| --- | --- | --- |
| Transporte | TCP binário (`olServer`) | HTTP/HTTPS REST (`cellHttp`) + TCP `989fls` |
| Criptografia | RSA-2048 pinado + AES-CBC/LZ4 | TLS padrão + header `X-SC-Tmx` |
| Corpo | Frames binários + XML/JSON | Form/Multipart (`t3h_bouNdaRY__...`) → Resposta **XML UTF-8** |
| Host padrão | Configurado via patch no emulador | `mlb15.api.wwsga.me:443` (chave `T6UQcXGYS9F9Mk4v`) |
| Rotas | `olServiceRequest` (`arena_team.*`, etc.) | 319+ rotas REST carregadas de `frontend\services.xml` |
| Autenticação | `olAuthLoginPS4` | `mlb_login.login` (`console_id`, `platform`, `ticket` base64) |

## Funcionalidades Diamond Dynasty (100% Solo/Local)

- **Identidade, Login e Recompensas**:
  - `mlb_login.login` / `post_update` + servidor TCP `989fls` (`127.0.0.1:10216`).
  - Ciclo diário de login (`mlb_login.check_daily`) com 9 carimbos (`stamps="1..9"`), 1 carta diária por dia UTC e +1 Standard Pack (`10081`) no dia 9.
  - Notificações de recompensa (`inventory.check_for_rewards`).
- **Elenco, Time e DD Player**:
  - Extração automática dos dados do próprio disco do usuário (`server/extract_disc_assets.py`): `live_roster.zip` (**1.297 jogadores reais 2015**), `item_data.xml` (**66 estádios, 68 equipamentos, 27 patrocínios**) e `services.xml`.
  - My Squad completo (aba `DD` + filtros por posição), Lineup/Rotação e logos customizados/padrão com ETag/304.
  - Criação e edição do DD Player (`roster_player_id=-1`), aparências JSON, arremessos, animações, treinamento e equipamentos (`inventory.view` com as 6 tabelas de metadados + bônus não destrutivos nos atributos).
- **Economia, Marketplace, Collections e Estádios**:
  - Pacotes e Pack Shop (`dlc_item.*`, `inventory.open_pack`).
  - **30 Legends oficiais** das franquias do MLB 15 (`MLB15_TEAM_LEGENDS`, `i_am_legend=true`, `rarity_id=5`) e **Collections** reais (`arena_collection.view` / `calculate` / `reward_me`) com bônus de **+5% de Stubs por coleção completa**.
  - **Marketplace** completo com filtro `LEGEND`, ordens instantâneas, taxa de 10% e **simulação offline de preenchimento de ordens** (10s–300s conforme proximidade do preço).
  - **66 estádios reais** de `item_data.xml` (30 MLB, 10 Classic, 26 Minor League) desbloqueáveis via `arena_buy_stadiums.*` ou Marketplace.
- **Partidas, Stats e Progressão**:
  - **Play vs CPU** (30 times MLB) com picks pós-jogo ponderados pela dificuldade.
  - **Extra Innings (XI)** com 6 times CPU, logos gerados e regras originais de Elo/Standings.
  - **Energia de arremessadores** (`pitcher_rotation_energy.view` / `update`, recuperação `+20` por partida).
  - Acúmulo de **estatísticas individuais 2015** por jogador, resumo de partida real (linescore, W/L pitcher, POTG), boxscore completo, histórico, conquistas e patches.

## Componentes

- **`src/online/mlb15_online.h` / `src/online/mlb15_online.cpp`** — Bridge HLE ativada com `MLB15_LOCAL_SERVER=1` ou `--online`.
- **`server/`** — Servidor Python 3 **sem dependências externas**:
  - `server/server.py` — HTTP/1.1 loopback (`127.0.0.1:10215`), `/health`, `/content/<arquivo>`, `/_watch_pid` (opt-in via `--allow-watch-pid`).
  - `server/fls.py` — Servidor TCP `989fls` (`127.0.0.1:10216`).
  - `server/xml_proto.py` — Envelope XML, parser form/multipart e `ServiceRegistry` (`frontend/services.xml`).
  - `server/rosters.py` — Loader de `live_roster.zip` (1.297 jogadores + mapa das 30 Legends oficiais).
  - `server/dd.py` — Estado persistente em `server/profiles/<nome>.json` e toda a lógica do Diamond Dynasty.
  - `server/routes.py` — Despachante para todas as rotas REST do `EBOOT.elf`.
  - `server/extract_disc_assets.py` — Extrator local dos assets da ISO/dump do usuário para `server/content/`.
  - `server/test_server.py` — Suíte de testes unitários e ponta a ponta via HTTP/FLS loopback.
- **`launcher/main.cpp`** — `MLB15Launcher.exe` sobe o servidor local **automaticamente por padrão** (sem toggle na UI).
- **`bat/Play_MLB15_Online.bat`** — Alternativa em linha de comando (sobe o servidor e inicia `MLB15Recomp.exe --online`).

## Uso Automático via `MLB15Launcher.exe` (Padrão)

O modo **Online / Diamond Dynasty** já vem **ativo por padrão** no `MLB15Launcher.exe` (não existe botão para ligar/desligar):

1. Na primeira execução, se `server/content/live_roster.zip` ou `item_data.xml` não existirem, o launcher roda `extract_disc_assets.py` automaticamente usando a ISO/pasta selecionada.
2. O launcher procura o runtime do servidor nesta ordem:
   1. `mlb15_server.exe` (binário standalone, se distribuído)
   2. `server\python\python.exe` (Python 3.13 embeddable oficial, incluído automaticamente nos ZIPs gerados por `tools/package_release.ps1` — zero dependência para o usuário final)
   3. `python` / `py -3` instalado no sistema
3. O servidor sobe oculto em `127.0.0.1:10215` (FLS `10216`) com `--allow-watch-pid`, logs em `%APPDATA%\MLB15Launcher\server.log`, e **encerra automaticamente quando o jogo fechar**.
4. Se o Python 3 ou a pasta `server/` não existirem, o launcher apenas exibe um aviso e inicia o jogo em modo offline sem bloquear.

## Uso Manual (CLI)

```powershell
# 1. Rodar somente o servidor
python -B server\server.py --port 10215 --profile player --verbose

# 2. Ou usar o script completo (servidor + jogo)
.\bat\Play_MLB15_Online.bat

# 3. Rodar a suíte de testes
python -B -m unittest discover -s server -p "test_*.py" -v
```

### Flags úteis do `server/server.py`

| Flag | Padrão | Descrição |
| --- | --- | --- |
| `--port` | `10215` | Porta TCP HTTP em `127.0.0.1` |
| `--fls-port` | `HTTP + 1` | Porta TCP do servidor de sessão `989fls` (`10216` por padrão) |
| `--profile` | `player` | Nome do arquivo em `server/profiles/<nome>.json` |
| `--online-id` | `PS3Player` | Nome exibido no login/perfil |
| `--stubs` | `5000` | Stubs iniciais para novos perfis |
| `--tickets` | `100` | Tickets iniciais para novos perfis |
| `--services-xml` | *(auto)* | Caminho para `frontend/services.xml` extraído do disco |
| `--roster-source` | *(auto)* | Pasta local com `live_roster.zip` / `item_data.xml` |
| `--log-file` | *(nenhum)* | Salva o log de requisições em arquivo |
| `--verbose` | `false` | Mostra nomes de parâmetros e anexos de cada requisição |
| `--allow-watch-pid` | `false` | Habilita `GET /_watch_pid?pid=<pid>` para encerrar o servidor automaticamente quando o jogo fechar |
