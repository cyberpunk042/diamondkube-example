include versions.env

.PHONY: cluster stack shop attack guard wizard fix test
cluster: ; ./scripts/cluster.sh
stack: ; ./scripts/stack.sh
shop: ; kubectl apply -k shop/base
attack: ; python3 scripts/attack.py
guard: ; kubectl apply -f runtime/
fix: ; kubectl apply -k shop/fixed
wizard: bin/ironkube-wizard ; ./bin/ironkube-wizard
test: bin/ironkube-wizard ; python3 scripts/test.py

bin/ironkube-wizard: versions.env
	GOBIN=$(CURDIR)/bin go install github.com/cyberpunk042/ironkube-wizard@$(WIZARD_VERSION)
	touch $@
