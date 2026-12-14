.PHONY: demo scan serve test grafico assets

demo:
	./bin/ara416 demo

scan:
	./bin/ara416 scan examples/locales

serve:
	./bin/ara416 serve

test:
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v

grafico:
	./bin/ara416 grafico > assets/grafico.svg

assets:
	python3 tools/gerar_assets.py
