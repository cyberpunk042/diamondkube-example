include versions.env

.PHONY: cluster stack shop attack wizard fix check restore nirmata test
cluster: ; ./scripts/cluster.sh
stack: ; ./scripts/stack.sh
shop: ; kubectl apply -k shop/base
attack: ; python3 scripts/attack.py
fix:
	./scripts/image.sh sign
	kubectl apply -k shop/fixed
nirmata: ; ./scripts/nirmata.sh
wizard: bin/ironkube-wizard ; ./bin/ironkube-wizard
check: bin/ironkube-wizard ; ./bin/ironkube-wizard check
restore: bin/ironkube-wizard ; ./bin/ironkube-wizard check -restore
test: bin/ironkube-wizard ; python3 scripts/test.py

bin/ironkube-wizard: versions.env
	GOBIN=$(CURDIR)/bin go install github.com/cyberpunk042/ironkube-wizard@$(WIZARD_VERSION)
	touch $@
