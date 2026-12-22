[app]
title = Enterprise Audit Ledger
package.name = enterpriseauditledger
package.domain = org.waleedkhan.erp
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,db
version = 1.0.0

requirements = python3,kivy
orientation = portrait
fullscreen = 0

android.api = 34
android.minapi = 24
android.ndk = 25b
android.build_tools = 34.0.0
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
