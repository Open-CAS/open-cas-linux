#
# Copyright(c) 2012-2022 Intel Corporation
# Copyright(c) 2025 Huawei Technologies
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

include ../tools/helpers.mk

CASCTL_DIR = /usr/lib/opencas
UDEVRULES_DIR = /usr/lib/udev/rules.d
METADATA_DIR:=$(PWD)/../.metadata
UTILS_DIR:=$(PWD)/../utils
UDEV:=$(shell which udevadm)
SYSTEMCTL := $(shell which systemctl)
PYTHON3 := $(shell which python3)

-include $(CURDIR)/../.metadata/cas_version

ifneq "$(wildcard /usr/lib/systemd/system)" ""
	SYSTEMD_DIR=/usr/lib/systemd/system
else
	SYSTEMD_DIR=/lib/systemd/system
endif

# Just a placeholder when running make from parent dir without install/uninstall arg
all: manpage

manpage:
ifeq ($(strip $(CAS_VERSION)),)
	$(error "No version file")
endif
	sed -e 's/__CAS_VERSION__/$(CAS_VERSION)/' \
		-e 's/__CAS_DATE__/$(firstword $(subst T, ,$(LAST_COMMIT_DATE)))/' \
		opencas.conf.5 | gzip -n > opencas.conf.5.gz
	sed -e 's/__CAS_VERSION__/$(CAS_VERSION)/' \
		-e 's/__CAS_DATE__/$(firstword $(subst T, ,$(LAST_COMMIT_DATE)))/' \
		casctl.8 | gzip -n > casctl.8.gz

clean:
	@rm -f opencas.conf.5.gz
	@rm -f casctl.8.gz

distclean: clean

install: install_files
ifeq (, $(PYTHON3))
	$(error package 'python3' not found)
else
	@$(UDEV) control --reload-rules
	@$(SYSTEMCTL) daemon-reload
	@$(SYSTEMCTL) -q enable open-cas-shutdown
	@$(SYSTEMCTL) -q enable open-cas
	@mandb -q

install_files:
	@echo "Installing Open-CAS utils"

	@install -m 644 -D $(UTILS_DIR)/opencas.conf $(DESTDIR)/etc/opencas/opencas.conf
	@install -m 644 -D $(UTILS_DIR)/ioclass-config.csv $(DESTDIR)/etc/opencas/ioclass-config.csv
	@install -m 644 -D $(METADATA_DIR)/cas_version $(DESTDIR)/var/lib/opencas/cas_version
	@install -m 644 -D opencas.conf.5.gz $(DESTDIR)/usr/share/man/man5/opencas.conf.5.gz

	@install -m 644 -D opencas.py $(DESTDIR)$(CASCTL_DIR)/opencas.py
	@install -m 755 -D casctl $(DESTDIR)$(CASCTL_DIR)/casctl
	@install -m 755 -D open-cas-loader.py $(DESTDIR)$(CASCTL_DIR)/open-cas-loader.py

	@install -m 644 -D etc/dracut.conf.d/opencas.conf $(DESTDIR)/etc/dracut.conf.d/opencas.conf

	@install -m 755 -d $(DESTDIR)/usr/sbin
	@ln -fs $(CASCTL_DIR)/casctl $(DESTDIR)/usr/sbin/casctl

	@install -m 644 -D 60-persistent-storage-cas-load.rules $(DESTDIR)$(UDEVRULES_DIR)/60-persistent-storage-cas-load.rules
	@install -m 644 -D 60-persistent-storage-cas.rules $(DESTDIR)$(UDEVRULES_DIR)/60-persistent-storage-cas.rules

	@install -m 644 -D casctl.8.gz $(DESTDIR)/usr/share/man/man8/casctl.8.gz

	@install -m 644 -D open-cas-shutdown.service $(DESTDIR)$(SYSTEMD_DIR)/open-cas-shutdown.service
	@install -m 644 -D open-cas.service $(DESTDIR)$(SYSTEMD_DIR)/open-cas.service
	@install -m 755 -D open-cas.shutdown $(DESTDIR)$(SYSTEMD_DIR)/../system-shutdown/open-cas.shutdown
endif

uninstall:
	@echo "Uninstalling Open-CAS utils"

	$(call remove-file,$(DESTDIR)/etc/opencas/opencas.conf)
	$(call remove-file,$(DESTDIR)/etc/opencas/ioclass-config.csv)
	$(call remove-directory,$(DESTDIR)/etc/opencas)
	$(call remove-file,$(DESTDIR)/var/lib/opencas/cas_version)
	$(call remove-directory,$(DESTDIR)/var/lib/opencas)
	$(call remove-file,$(DESTDIR)/usr/share/man/man5/opencas.conf.5.gz)

	$(call remove-file,$(DESTDIR)$(CASCTL_DIR)/opencas.py)
	$(call remove-file,$(DESTDIR)$(CASCTL_DIR)/casctl)
	$(call remove-file,$(DESTDIR)$(CASCTL_DIR)/open-cas-loader.py)
	$(call remove-directory,$(DESTDIR)$(CASCTL_DIR))

	$(call remove-file,$(DESTDIR)/etc/dracut.conf.d/opencas.conf)

	$(call remove-file,$(DESTDIR)/usr/sbin/casctl)

	$(call remove-file,$(DESTDIR)/usr/share/man/man8/casctl.8.gz)

	$(call remove-file,$(DESTDIR)$(UDEVRULES_DIR)/60-persistent-storage-cas-load.rules)
	$(call remove-file,$(DESTDIR)$(UDEVRULES_DIR)/60-persistent-storage-cas.rules)
	@$(UDEV) control --reload-rules

	@if [ -f $(DESTDIR)$(SYSTEMD_DIR)/open-cas-shutdown.service ]; then \
		$(SYSTEMCTL) -q disable open-cas-shutdown; \
	fi
	@if [ -f $(DESTDIR)$(SYSTEMD_DIR)/open-cas.service ]; then \
		$(SYSTEMCTL) -q disable open-cas; \
	fi
	@$(SYSTEMCTL) daemon-reload

	$(call remove-file,$(DESTDIR)$(SYSTEMD_DIR)/open-cas-shutdown.service)
	$(call remove-file,$(DESTDIR)$(SYSTEMD_DIR)/open-cas.service)
	$(call remove-file,$(DESTDIR)$(SYSTEMD_DIR)/../system-shutdown/open-cas.shutdown)

# Steps of the in-flight upgrade, driven by 'make upgrade' in the top
# directory. User configuration is preserved across uninstall/install;
# this is the place to migrate it if the format ever changes.
CONFIG_FILES = /etc/opencas/opencas.conf /etc/opencas/ioclass-config.csv

upgrade_preserve:
	@echo "Preserving Open-CAS configuration"
	@for file in $(CONFIG_FILES); do \
		if [ -f $$file ]; then \
			install -m 644 -D $$file $(UPGRADE_DIR)$$file || exit 1; \
		fi; \
	done

upgrade_restore:
	@echo "Restoring Open-CAS configuration"
	@for file in $(CONFIG_FILES); do \
		if [ -f $(UPGRADE_DIR)$$file ]; then \
			install -m 644 -D $(UPGRADE_DIR)$$file $$file || exit 1; \
		fi; \
	done

.PHONY: install uninstall clean distclean upgrade_preserve upgrade_restore
