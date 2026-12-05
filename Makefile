IMAGE := adversarial-agent:local

.PHONY: run test eval watch replay

run:
	docker build -t $(IMAGE) .
	docker run --rm -v "$(CURDIR)/out:/app/out" $(IMAGE)

test:
	PYTHONPATH=src python -m unittest discover -s tests -t .

eval:
	PYTHONPATH=src python -m adversarial_agent --out out

watch:
	PYTHONPATH=src python -m adversarial_agent.view.watch --scenario adaptive_adversaries

replay:
	PYTHONPATH=src python -m adversarial_agent.view.replay --scenario regime_switching --out out/replay.html
