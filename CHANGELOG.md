# Changelog

## 1.0.0 — 2026-12-14

- Primeira versão do ARA 416 — Passaporte, auditor de i18n 100% local.
- Compara JSONs de tradução com o idioma base: chaves faltantes, órfãs,
  vazias, placeholders divergentes (`{nome}`, `{{nome}}`, `%(nome)s`,
  `%s`/`%d`), pluralização ausente e cobertura por idioma.
- Carimbo APROVADO/NEGADO com limiar de cobertura de 90%.
- CLI `demo`/`scan`/`serve`/`grafico`/`help`; `scan` sai 1 com idioma
  negado, pronto para CI.
- Interface web em 127.0.0.1:4160: passaporte aberto com capa
  azul-marinho, brasão, foto, perfurações e carimbos rotacionados.
- API JSON local (`/api/saude`, `/api/demo`, `/api/auditar`,
  `/api/grafico.svg`) com erros 400/404/405.
- Exemplo embutido determinístico (pt/fr/en/es/de) e gráfico SVG
  gerado pelo código, conferido byte a byte nos testes.
