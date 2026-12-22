[app]
title = My Android App
package.name = myandroidapp
package.domain = org.waleedkhan
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json
version = 0.1

# Keep requirements minimal for reliable builds
requirements = python3,kivy

orientation = portrait
fullscreen = 0

# Modern Android SDK & architecture settings
android.api = 35
android.minapi = 24
android.build_tools_version = 34.0.0
android.archs = arm64-v8a
android.accept_sdk_license = True
