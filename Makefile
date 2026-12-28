PHXC     ?= phxc
SRC_DIR  := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
ROOT_DIR := $(patsubst %/,%,$(dir $(SRC_DIR)))
BUILD    := $(SRC_DIR)/build
DIST     := $(ROOT_DIR)/dist
NAME     := $(notdir $(SRC_DIR))
VERSION  := 1.0.0

BIN      := $(BUILD)/phx_browser
TEST_BIN := $(BUILD)/phx_browser_tests

.PHONY: all test build package clean

all: test build

$(BUILD):
	mkdir -p $(BUILD)

test: $(BUILD)
	$(PHXC) $(SRC_DIR)/test_suite.phx -o $(TEST_BIN)
	$(TEST_BIN)

build: $(BUILD)
	$(PHXC) $(SRC_DIR)/main.phx -o $(BIN)

package: all
	mkdir -p $(DIST)
	cd $(ROOT_DIR) && tar -cJf $(DIST)/phx_browser-$(VERSION).tar.xz $(NAME)/
	cd $(ROOT_DIR) && zip -rq $(DIST)/phx_browser-$(VERSION).zip $(NAME)/

clean:
	rm -rf $(BUILD) $(DIST)
