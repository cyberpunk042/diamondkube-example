include versions.env

.PHONY: cluster stack shop attack wizard fix check restore watch report nirmata test zero-trust test-zero
cluster: ; ./scripts/cluster.sh
stack: ; ./scripts/stack.sh
shop: ; kubectl apply -k shop/base
attack: ; python3 scripts/attack.py
fix:
	./scripts/image.sh sign
	kubectl apply -k shop/fixed
zero-trust:
	./scripts/image.sh all
	kubectl apply -k shop/zero
	./scripts/zero.sh
nirmata: ; ./scripts/nirmata.sh
wizard: bin/diamondkube ; ./bin/diamondkube
check: bin/diamondkube ; ./bin/diamondkube check
restore: bin/diamondkube ; ./bin/diamondkube check -restore
watch: bin/diamondkube ; ./bin/diamondkube watch
report: bin/diamondkube ; ./bin/diamondkube report
test: bin/diamondkube ; python3 scripts/test.py
test-zero: bin/diamondkube ; python3 scripts/test_zero.py

bin/diamondkube: versions.env
	GOBIN=$(CURDIR)/bin go install github.com/cyberpunk042/diamondkube@$(DIAMONDKUBE_VERSION)
	touch $@
