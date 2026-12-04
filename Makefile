IMAGE := adversarial-mm:local

.PHONY: run test eval

run:
	docker build -t $(IMAGE) .
	docker run --rm -v "$(CURDIR)/out:/app/out" $(IMAGE)

test:
	PYTHONPATH=src python -m unittest discover -s tests -t .

eval:
	PYTHONPATH=src python -m mm --out out
