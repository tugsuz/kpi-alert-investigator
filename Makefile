.PHONY: test demo page cases check pilot tune final score

DATA ?= data/events.csv
OUT ?= out

test:
	pytest -q

demo:
	python -m investigator.demo

page:
	python -m investigator.app --queue demo_out/queue

cases:
	python -m bench.make_cases --data $(DATA)

check:
	python -m bench.check_cases --data $(DATA)

pilot:
	python -m evals.run_bench --data $(DATA) --out $(OUT) --phase pilot

tune:
	python -m evals.run_bench --data $(DATA) --out $(OUT) --phase tune

final:
	python -m evals.run_bench --data $(DATA) --out $(OUT) --phase test --final

score:
	python -m evals.score --records $(OUT)/test/records --write results/test
