SUBDIRS := node apps

.PHONY: all init up down itest itest-core itest-knots $(SUBDIRS)

all: $(SUBDIRS)

$(SUBDIRS):
	$(MAKE) -C $@

init:
	./init.sh

up:
	@NODE_OBSERVABILITY_CONFIG_DIR="$(CURDIR)/node/observability/config" docker compose -p $(PROJECT) \
		-f node/docker-compose.yml \
		-f node/haproxy/docker-compose.yml \
		$(if $(filter yes,$(NODE_MDNS_ENABLED)),-f node/mdns/docker-compose.yml) \
		$(if $(filter yes,$(APP_BITCOINCORE_ENABLED)),-f apps/bitcoincore/docker-compose.yml) \
		$(if $(filter yes,$(APP_BITCOINKNOTS_ENABLED)),-f apps/bitcoinknots/docker-compose.yml) \
		$(if $(filter yes,$(APP_DATUMGATEWAY_ENABLED)),-f apps/datumgateway/docker-compose.yml) \
		-f apps/mempool/docker-compose.yml \
		-f apps/electrs/docker-compose.yml \
		$(if $(filter yes,$(NODE_OBSERVABILITY_ENABLED)),-f node/observability/docker-compose.yml) \
		 up -d

down:
	@docker compose -p $(PROJECT) down

itest:
	python3 itests/run.py $(ITEST_ARGS)

itest-core:
	python3 itests/run.py --node bitcoincore $(ITEST_ARGS)

itest-knots:
	python3 itests/run.py --node bitcoinknots $(ITEST_ARGS)
