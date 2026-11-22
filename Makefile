SUBDIRS := node apps

.PHONY: all init up down test test-core test-knots $(SUBDIRS)

all: $(SUBDIRS)

$(SUBDIRS):
	$(MAKE) -C $@

init:
	./init.sh

up:
	@docker compose -p $(PROJECT) \
		-f node/docker-compose.yml \
		-f node/haproxy/docker-compose.yml \
		$(if $(filter yes,$(NODE_MDNS_ENABLED)),-f node/mdns/docker-compose.yml) \
		$(if $(filter yes,$(APP_BITCOINCORE_ENABLED)),-f apps/bitcoincore/docker-compose.yml) \
		$(if $(filter yes,$(APP_BITCOINKNOTS_ENABLED)),-f apps/bitcoinknots/docker-compose.yml) \
		$(if $(filter yes,$(APP_DATUMGATEWAY_ENABLED)),-f apps/datumgateway/docker-compose.yml) \
		-f apps/mempool/docker-compose.yml \
		-f apps/electrs/docker-compose.yml \
		 up -d

down:
	@docker compose -p $(PROJECT) down

test:
	python3 tests/integration/run.py $(TEST_ARGS)

test-core:
	python3 tests/integration/run.py --node bitcoincore $(TEST_ARGS)

test-knots:
	python3 tests/integration/run.py --node bitcoinknots $(TEST_ARGS)
