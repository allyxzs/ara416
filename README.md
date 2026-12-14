<p align="center"><img src="assets/demo.gif" alt="ARA 416 Passaporte em ação: carimbos de visto por idioma" width="820"></p>

<p align="center"><img src="assets/logo.svg" alt="Logo do ARA 416 — Passaporte" width="150"></p>

# ARA 416 — Passaporte

**Nenhuma chave sem visto.**

Auditor de i18n **100% local**: lê os arquivos JSON de tradução de cada
idioma, compara todos com o idioma base e carimba o resultado —
APROVADO ou NEGADO — como um agente de fronteira conferindo vistos.
Nenhum arquivo de tradução sai da sua máquina: Python 3 só com a
biblioteca padrão, sem rede externa, servidor apenas em
`127.0.0.1:4160`.

<p align="center"><img src="assets/print.png" alt="Passaporte aberto com carimbos fr APROVADO e en/es/de NEGADO" width="820"></p>

## O que ele confere

Para cada idioma, contra o idioma base:

- **Chaves faltantes** — existem na base e não no idioma.
- **Chaves órfãs** — existem no idioma e não na base (tradução morta).
- **Chaves vazias** — presentes, mas com texto vazio ou só espaços.
- **Placeholders divergentes** — `{nome}` que virou `{name}`, `{segundos}`
  que sumiu. Reconhece `{nome}`, `{{nome}}`, `%(nome)s` e posicionais
  `%s`/`%d` (na ordem).
- **Pluralização ausente** — formas `itens_one`/`itens_other` (ou
  `itens.one`/`itens.other`) que a base tem e o idioma não.
- **Cobertura por idioma** — chaves presentes e não vazias ÷ chaves da
  base. O carimbo **APROVADO** exige cobertura ≥ 90%.
- Extras: valores que não são texto, frases longas idênticas à base
  (suspeita de não traduzida), chaves duplicadas no JSON e arquivos
  ilegíveis (reportados sem derrubar a varredura).

JSON aninhado é achatado com pontos: `{"menu": {"sair": "Sair"}}` vira a
chave `menu.sair`.

## Valores-âncora (exemplo embutido)

Base `pt` com **12 chaves**; problemas plantados nos outros idiomas:

| idioma | cobertura | carimbo | problemas |
|---|---|---|---|
| fr | 100,0% | APROVADO | 0 |
| en | 83,3% | NEGADO | 5 (falta `menu.ajuda`, órfã `menu.legado`, `erro.generico` vazio, `{nome}`→`{name}`, `erro.rede` sem `{segundos}`) |
| es | 66,7% | NEGADO | 4 (inclui plural `app.itens_one` ausente) |
| de | 25,0% | NEGADO | 10 (plural inteiro ausente) |

Resumo: **1 aprovado, 3 negados, 19 problemas, cobertura média 68,8%**.

<p align="center"><img src="assets/grafico.svg" alt="Gráfico de cobertura por idioma" width="820"></p>

## Como rodar

Requer Python 3.10+ (testado em 3.12). Sem dependências.

```sh
./bin/ara416 demo                          # audita o exemplo embutido
./bin/ara416 scan examples/locales         # audita uma pasta de JSONs
./bin/ara416 scan caminho/locales --base pt --json
./bin/ara416 serve                         # http://127.0.0.1:4160
./bin/ara416 grafico > assets/grafico.svg  # regenera o gráfico
./bin/ara416 help
```

`scan` lê `<pasta>/*.json` (um idioma por arquivo: `pt.json`, `en.json`,
`pt-BR.json`…) e sai com código **1** se algum idioma for NEGADO ou
algum arquivo estiver ilegível — pronto para travar o CI quando uma
tradução quebra. Código 2 é erro de uso (pasta/base inexistente).

Na interface web você vê o passaporte aberto — capa azul-marinho com
brasão, foto e perfurações à esquerda; páginas pautadas à direita onde
cada idioma recebe seu carimbo rotacionado. Clique num carimbo para ver
os problemas daquele idioma, ou cole um JSON `{"pt": {...}, "en": {...}}`
e audite na hora.

## API local

| rota | método | resposta |
|---|---|---|
| `/` | GET | o passaporte (HTML, sem CDN) |
| `/api/saude` | GET | `{"ok": true, "versao": "1.0.0", ...}` |
| `/api/demo` | GET | relatório do exemplo embutido |
| `/api/auditar` | POST | `{"base": "pt", "arquivos": {"pt": {...}, "en": {...}}}` → relatório |
| `/api/grafico.svg` | GET | gráfico SVG de cobertura |

Erros em JSON: 400 (pedido inválido), 404 (rota desconhecida),
405 (método não permitido). Corpo do POST limitado a 1 MB.

## Privacidade

Tudo roda localmente. O servidor escuta **somente em 127.0.0.1:4160**,
não faz nenhuma requisição externa e não grava nada em disco. Seus
arquivos de tradução nunca saem da máquina.

## Limitações

- Só JSON (um arquivo por idioma, na raiz da pasta indicada) — sem
  `.po`, `.yaml`, `.properties` ou subpastas por locale.
- Plural é conferido contra as formas presentes na **base**, não contra
  as regras CLDR de cada idioma (um idioma que exige `few`/`many` além
  da base não é cobrado por isso).
- Cobertura mede presença, não qualidade: uma tradução errada mas
  presente conta como válida (frases longas idênticas à base são só
  sinalizadas como suspeitas).
- Placeholders posicionais são comparados por posição, sem conferir o
  tipo (`%s` vs `%d` na mesma posição não é divergência).

## Desenvolvimento

```sh
make test      # unittest: núcleo, varredura, API e gráfico byte a byte
make demo
make grafico   # regenera assets/grafico.svg (determinístico)
make assets    # regenera demo.gif/print.png (requer Pillow)
make serve
```

Estrutura: `src/ara416.py` (núcleo + servidor + UI), `bin/ara416`
(lançador), `tests/`, `examples/locales/` (os mesmos dados da demo),
`tools/gerar_assets.py`, `assets/`.

## Licença

MIT © 2026 allyxzs — veja [LICENSE](LICENSE).
