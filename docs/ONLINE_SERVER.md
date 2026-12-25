# MLB 15: The Show (BCUS00236) — Local Online Server

Inspirado na arquitetura de servidores locais do ChronoRixun ([show20-pc/server](https://github.com/ChronoRixun/show20-pc/tree/main/server), `show23-pc`, `show24-pc`, `show26-pc`), mas adaptado ao protocolo real do **MLB 15 no PS3**.

## Diferença Arquitetural: PS4 (`show20-pc`+) vs PS3 (`MLB 15`)

| Aspecto | Show 20–26 (PS4/PS5) | MLB 15: The Show (PS3 `BCUS00236`) |
| --- | --- | --- |
| Transporte | TCP binário (`olServer`) | HTTP/HTTPS REST (`cellHttp`) |
| Criptografia | RSA-2048 pinado + AES-CBC/LZ4 | TLS padrão + header `X-SC-Tmx` |
| Corpo | Frames binários + XML/JSON | Form/Multipart (`t3h_bouNdaRY__...`) → Resposta **XML UTF-8** |
| Host padrão | Configurado via patch no emulador | `mlb15.api.wwsga.me:443` (chave `T6UQcXGYS9F9Mk4v`) |
| Rotas | `olServiceRequest` (`arena_team.*`, etc.) | 319 rotas REST carregadas de `frontend\services.xml` |
| Autenticação | `olAuthLoginPS4` | `mlb_login.login` (`console_id`, `platform`, `ticket` base64) |

## Componentes Criados

- **`src/online/mlb15_online.h` / `src/online/mlb15_online.cpp`** — Bridge HLE opt-in (não modifica o submódulo `ps3recomp/`):
  - Ativada **somente** com `MLB15_LOCAL_SERVER=1` ou `--online`.
  - Redireciona todo tráfego `cellHttp`/`https` para `127.0.0.1:10215` (ou `MLB15_SERVER_HOST:MLB15_SERVER_PORT`).
  - Corrige ABI real de PS3 para `cellHttpUtilParseUri`, `cellHttpUtilBase64Encoder`, `cellHttpCreateClient`, `cellHttpRequestAddHeader`, `cellHttpResponseGetHeader`, `cellHttpSendRequest` e `cellHttpRecvResponse`.
  - Fornece identidade PSN local + ticket local para `sceNpManager*` e estado `IPObtained` para `cellNetCtl*`.
- **`server/`** — Servidor Python 3 **sem dependências externas**:
  - `server/server.py` — HTTP/1.1 loopback (`127.0.0.1:10215`), `/health`, `/content/<arquivo>`.
  - `server/xml_proto.py` — Envelope `<result><status><id>0</id>...</status>...</result>`, parser URL-encoded + multipart (com boundary nativo do MLB 15) e `ServiceRegistry` (suporta `frontend/services.xml`).
  - `server/dd.py` — Perfil persistente em `server/profiles/<nome>.json`, elenco inicial (26 cartas fictícias), abertura de pacotes, edição de time/uniforme/logo, lineup/rotação e partidas vs CPU.
  - `server/routes.py` — Despachante para todas as 319 rotas extraídas do `EBOOT.elf`.
  - `server/rosters.py` — Manifesto opcional `content_update.latest` com MD5 real.
  - `server/test_server.py` — Suíte de testes unitários e ponta a ponta via HTTP loopback.
- **`bat/Play_MLB15_Online.bat`** — Sobe o servidor local (se ainda não estiver rodando) e executa `MLB15Recomp.exe --online --server-port=10215`.

## Como Usar

```powershell
# 1. Rodar somente o servidor (opcional — o .bat também inicia automaticamente)
python -B server\server.py --port 10215 --profile player --verbose

# 2. Ou usar o script completo (servidor + jogo)
.\bat\Play_MLB15_Online.bat

# 3. Opções úteis do jogo
.\build\MLB15Recomp.exe --online --server-port=10215 --online-id=MeuID --online-trace
```

### Flags úteis do `server/server.py`

| Flag | Padrão | Descrição |
| --- | --- | --- |
| `--port` | `10215` | Porta TCP em `127.0.0.1` |
| `--profile` | `player` | Nome do arquivo em `server/profiles/<nome>.json` |
| `--online-id` | `PS3Player` | Nome exibido no login/perfil |
| `--stubs` | `5000` | Stubs iniciais para novos perfis |
| `--tickets` | `100` | Tickets iniciais para novos perfis |
| `--services-xml` | *(nenhum)* | Caminho para `frontend/services.xml` extraído do disco |
| `--roster-source` | *(nenhum)* | Pasta local com arquivos de roster para `content_update.latest` |
| `--log-file` | *(nenhum)* | Salva o log de requisições em arquivo |
| `--verbose` | `false` | Mostra nomes de parâmetros e anexos de cada requisição |

## Evolução Guiada por Logs (Método ChronoRixun)

Quando o jogo acessar uma rota ainda não mapeada exatamente ou cujo URI venha de `frontend/services.xml`, o servidor registra:

```text
[UNHANDLED] POST /caminho/qualquer (resolved=...) params=[...] -> empty OK
```

e mesmo assim devolve `<status><id>0</id></status>` para não derrubar a tela. Com esses logs (e `--services-xml`), basta refinar o XML exato da rota em `server/routes.py` ou `server/dd.py`.
