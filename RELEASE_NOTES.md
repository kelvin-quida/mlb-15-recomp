# MLB 15: The Show (BCUS00236) — Release Notes `0.1.0`

Primeira release experimental jogável da recompilação estática de **MLB 15: The Show (PS3 / BCUS00236)** para Windows x64 via `ps3recomp` + Direct3D 12.

---

## Principais Melhorias e Correções

### Áudio
- **Mixagem WASAPI estável (`cellAudio`):** cadência corrigida com relógio QPC + `GetCurrentPadding` e buffer configurado (`PS3_AUDIO_BUF_MS=150`), eliminando chiados, picotes e *underruns* durante menus e partidas 3D (`187.5 blocks/s`, `underruns 0`, `holes 0+0`).

### Gráficos (RSX → Direct3D 12)
- **Correção de cores estouradas/neon e ruído RGB:** suporte adequado a render targets e cubemaps offscreen (`OffCube`), aumento do pool de render targets (`MAX_OFF_RTS=512`), flush preventivo (`d3d12_flush_if_full`) e liberação adiada de recursos GPU (`d3d12_defer_release`), corrigindo o erro `DXGI_ERROR_DEVICE_REMOVED (0x887A0005)` e a iluminação de dugout/estádio.
- **Correção de geometria explodida (Edge Geometry / SPURS) e travamentos JTS:**
  - Ativado `SPURS_IDLE_PROBE=0` e `PS3RECOMP_SPURS_STORE_WAKE=1` para o gerenciador `Wws_Job` (`MeshJobs0`/`MeshJobs1`), impedindo que os jobs SPU sobrescrevam os buffers dinâmicos de vértices antes da conclusão do RSX.
  - Adicionado `GCM_PREPARE_FLIP_ONLY=1`, deduplicação de *retries* em `cellGcmSetFlipImmediate` e `GCM_PARK_GRACE_MS=15000`, eliminando travamentos por *jump-park* e falhas de sincronização de flip.
- **Otimizações de desempenho:**
  - Cache de descritores SRV (`s_srv_cache`) reduzindo drasticamente chamadas D3D12 no prepass.
  - Filtro O(1) para busca de render targets offscreen (`off_rt_find`).
  - Tabelas LUT para decodificação rápida de vértices (`S1`, `SF`, `UB`) e resolução de endereços fora do loop por vértice.

---

## Requisitos para Executar (`dist`)

- **Sistema:** Windows 10/11 64-bit com GPU compatível com Direct3D 12
- **Espaço livre:** recomenda-se manter **pelo menos 5 GB livres no drive `C:`** (o jogo verifica espaço livre em disco no boot)
- **Arquivos do jogo (não incluídos):**
  1. Coloque seu `EBOOT.ELF` descriptografado (de `BCUS00236`) na pasta `input/`
  2. Tenha a ISO de *MLB 15: The Show (USA)* e ajuste `PS3_ISO_PATH` / `PS3_ISO_DKEY` se necessário (padrão configurado no `Play_MLB15.bat`)
  3. Execute `Play_MLB15.bat`
