# Development environment

**Status:** Proposed. This guide sets up a Windows 10 or 11 machine with PowerShell 7 ([ADR-0002](../adr/0002-build-toolchain.md)) so that one lead can build, test and check their own area alone. Eight tools are on record on one Windows 11 machine, as of 2026-12-30 ([Android lead verification](#android-lead-verification-windows-11)); this guide calls it the recorded machine. CI runs the check commands on Linux ([CI workflows](../../.github/workflows/README.md)); which install steps were used on the recorded machine is not on record. A value marked "open: confirmed at the first build" is not confirmed by the documentation read for this guide, and the person who sets up the first machine settles it and records it here. That first build has taken place. What it left open is marked "open" below, with what would settle it.

The [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md) (section 5) says that setup records the exact versions of the tools, so any member can reproduce the build. This guide does that in the table under [Check your versions](#check-your-versions).

The three roles are written exactly `android`, `ai-ml` and `data-platform` in every table and command. With `-Pcivicwindow.role=<role>` the build includes only that role's projects; without it, the build includes every project ([role onboarding](ROLE_ONBOARDING.md), [role configurations](../../role-configs/README.md)).

## What to install

Install only what your role's table lists. A tool is in a role's table only if that role's build, checks or tests need it. Install the "Every member" tools first, then the tools of your role.

Run the commands in PowerShell 7. The version column is the exact version to install; open: no run of these install steps is on record. A setup that writes down its steps settles it.

### Every member

| Tool | Exact version | Official source | Why the project needs it | Check and what it prints | Roles |
|---|---|---|---|---|---|
| Git for Windows | 2.56.1 (on the recorded machine) | [git-scm.com, "Download for Windows"](https://git-scm.com/install/windows) | The Software Design Document (section 5) lists Git among the recorded tools; the [branching policy](../../governance/BRANCHING_POLICY.md) and the [worktree guide](WORKTREE_GUIDE.md) use it | `git --version` prints the installed version; open: the exact text. A copy of the output settles it | android, ai-ml, data-platform |
| Eclipse Temurin JDK 17 (Windows x64 MSI) | 17.0.21+9 (on the recorded machine) | [Eclipse Adoptium, Windows installation](https://adoptium.net/installation/windows/); the version is from [Adoptium's release API](https://api.adoptium.net/v3/assets/latest/17/hotspot?architecture=x64&image_type=jdk&os=windows) | [ADR-0002](../adr/0002-build-toolchain.md) (JDK 17); the Android Gradle Plugin 9.3 needs JDK 17 as its minimum and default ([release notes](https://developer.android.com/build/releases/agp-9-3-0-release-notes)); the `civicwindow.base` plugin sets a JDK 17 toolchain; CI uses Temurin | `./gradlew --version` reports Gradle 9.6.0 and JDK 17. `java -version` prints the installed JDK version. Open: the exact text of both. A copy of the output settles it | android, ai-ml, data-platform |
| PowerShell 7 (the 7.6 LTS line) | 7.6 or later (7.6.6 is the current LTS); installed with `winget`. Which version `winget` installs is open: the next install with it settles it, and 7.7 is accepted (the recorded machine has 7.7.1) | Microsoft Learn, ["PowerShell support lifecycle"](https://learn.microsoft.com/en-us/powershell/scripting/install/powershell-support-lifecycle) and ["Install PowerShell on Windows"](https://learn.microsoft.com/en-us/powershell/scripting/install/installing-powershell-on-windows) | [ADR-0002](../adr/0002-build-toolchain.md) (Windows 10 and 11 with PowerShell 7); every command in the project's guides | `$PSVersionTable` prints a table that includes PSVersion | android, ai-ml, data-platform |

Install steps (open: no run of them is on record; a setup that writes down its steps settles it):

1. Git: run the installer `Git-2.56.1-64-bit.exe` from the Git download page.
2. JDK: run `OpenJDK17U-jdk_x64_windows_hotspot_17.0.21_9.msi` (install for all users, x64).
3. PowerShell 7:

   ```powershell
   winget install --id Microsoft.PowerShell --source winget
   ```

   The command has no version in it. Open: which version it installs. The next install with it settles it.
4. Set the `JAVA_HOME` environment variable to the folder of the Temurin 17 JDK, so that a terminal build uses it. Gradle run in a terminal uses the JDK that `JAVA_HOME` names ([Java versions in Android builds](https://developer.android.com/build/jdks)). Open: the Windows command. The next setup that uses one settles it.

The Microsoft Build of OpenJDK 17 is also an LTS JDK 17 ([download page](https://learn.microsoft.com/en-us/java/openjdk/download)). It is not the project's choice, because CI uses Temurin and a terminal build then matches CI.

### The android role

| Tool | Exact version | Official source | Why the project needs it | Check and what it prints | Roles |
|---|---|---|---|---|---|
| Android Studio | Rabbit 2 (2026.2.2), or any version whose Android Gradle Plugin range reaches 9.3, from Quail 2 (2026.1.2) on (the recorded machine has 2026.2.3) | Android Developers, ["Android Studio releases"](https://developer.android.com/studio/releases) and ["Download Android Studio"](https://developer.android.com/studio) | [ADR-0002](../adr/0002-build-toolchain.md) (a current stable Android Studio that supports the Android Gradle Plugin 9.3) | The "About" window shows the version; open: the printed text. A look at the window settles it | android |
| Android SDK Platform, API level 37 | API level 37, Android 17 (on the recorded machine) | Android Developers, ["sdkmanager"](https://developer.android.com/tools/sdkmanager) and ["uses-sdk element"](https://developer.android.com/guide/topics/manifest/uses-sdk-element) | [ADR-0003](../adr/0003-android-sdk-levels.md) (compile level 37); the build files | The SDK Manager lists the platform as installed. The package name for `sdkmanager` is open: the tool's own list settles it | android |
| Android SDK Build-Tools | 36.0.0 (on the recorded machine) | Android Developers, ["Android Gradle plugin 9.3 release notes"](https://developer.android.com/build/releases/agp-9-3-0-release-notes) | The Android Gradle Plugin 9.3's minimum and default build tools | The SDK Manager lists build-tools 36.0.0 as installed. The latest stable build-tools release is open: the SDK Manager's list settles it | android |
| Android SDK Platform-Tools (`adb`) | 37.0.1 (the recorded machine has a later one, 37.0.3) | Android Developers, ["SDK Platform Tools release notes"](https://developer.android.com/tools/releases/platform-tools) | Physical-device testing ([ADR-0003](../adr/0003-android-sdk-levels.md); the Software Design Document's device rule) | `adb version`; open: the printed text. A copy of the output settles it | android |
| Physical-device setup (steps, not a tool) | developer options, USB debugging, the Windows USB driver, and optional wireless debugging; the licence step `sdkmanager --licenses` (open: no run of these steps is on record; the first device setup that is written down settles it) | Android Developers, ["Configure on-device developer options"](https://developer.android.com/studio/debug/dev-options), ["Run apps on a hardware device"](https://developer.android.com/studio/run/device) and ["sdkmanager"](https://developer.android.com/tools/sdkmanager) | Device tests are required ([ADR-0009](../adr/0009-test-libraries-and-coverage.md); the Software Design Document's device rule) | The device appears in Android Studio's device list; open: the printed text. The same setup settles it | android |

Android Studio runs on its own bundled JetBrains Runtime. Set Android Studio's Gradle JDK setting to the same Temurin 17 JDK as `JAVA_HOME`, so that a build started from Android Studio and a build started in a terminal use the same JDK ([Java versions in Android builds](https://developer.android.com/build/jdks)). Open: the menu path of the setting. A look at it in Android Studio settles it.

The main route to the SDK Platform and the Build-Tools is Android Studio's SDK Manager. `sdkmanager` is the command-line route for a setup without Android Studio; its page marks it deprecated in favour of the Android CLI's `android sdk` command, whose syntax is open: the first use of the command settles it. To accept the SDK licences in a command-line-only setup (open: no run is on record; the first such setup settles it):

```powershell
sdkmanager --licenses
```

### The data-platform role

| Tool | Exact version | Official source | Why the project needs it | Check and what it prints | Roles |
|---|---|---|---|---|---|
| uv | 0.13.7 (the version CI uses) | Astral uv documentation, ["Installation"](https://docs.astral.sh/uv/getting-started/installation/) | [ADR-0008](../adr/0008-python-lock-tool.md) (the lock tool); [`ml/README.md`](../../ml/README.md) | `uv --version`; open: the printed text. A copy of the output settles it | data-platform, ai-ml |
| Python 3.12, installed through uv | 3.12 (`uv python install 3.12`), the version CI uses; the patch release uv installs on Windows is not stated, open: the output of that command settles it | Astral uv documentation, ["Installing Python"](https://docs.astral.sh/uv/guides/install-python/) | [ADR-0005](../adr/0005-python-environment.md) (`.python-version` and `requires-python`) | `uv run pytest` from the `ml` folder: the environment test `test_interpreter_is_python_3_12` fails on another interpreter; the CI job `python-checks` runs it | data-platform, ai-ml |

Install uv, then Python (open: no run of these two commands on Windows is on record; the next setup settles it):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.13.7/install.ps1 | iex"
uv python install 3.12
```

Python is installed through uv because python.org's current 3.12 release, 3.12.16, has no Windows installer, and the newest one with an installer on the saved pages is 3.12.10, and 3.12 is in its security-only period until 2028-10 ([Python releases for Windows](https://www.python.org/downloads/windows/), [status of Python versions](https://devguide.python.org/versions/)). `.python-version` stays the pin. A member who prefers an installer can use the [3.12.10 installer](https://www.python.org/downloads/release/python-31210/); the latest 3.12 release, [3.12.16](https://www.python.org/downloads/release/python-31216/), is source only. Releases from 3.12.11 on are source only, security fixes without an installer ([PEP 693](https://peps.python.org/pep-0693/)).

Create the Python environment from the `ml` folder. The first time, `uv sync` makes `ml/uv.lock`; check the new file in and do not edit it by hand. That has been done: the file is in the repository. After that, `uv sync --locked` fails when `pyproject.toml` changed without a new lock file ([`ml/README.md`](../../ml/README.md)):

```powershell
Set-Location ml
uv sync
uv sync --locked
```

### The ai-ml role

| Tool | Exact version | Official source | Why the project needs it | Check and what it prints | Roles |
|---|---|---|---|---|---|
| The data-platform tools above: uv and Python 3.12 | as listed in the table above | as listed in the table above | [ADR-0007](../adr/0007-module-and-build-structure.md) (the `ai-ml` role build) | as listed in the table above | ai-ml |
| The `ml/` dependencies from the lock file | the versions in `ml/uv.lock`, which CI installs | the lock file, `ml/uv.lock` | [ADR-0008](../adr/0008-python-lock-tool.md) | `uv sync --locked` in the `ml` folder; the CI job `python-checks` runs it | ai-ml |

## Check your versions

Write the exact installed versions in this table on your machine, in your own notes or in the ticket that sets you up. Use only the rows of your role. The recorded machine has the expected versions or accepted later ones, except the Platform-Tools: 37.0.3 instead of 37.0.1. uv and Python are not on that record; CI uses the expected versions of both.

| Tool | Expected version | Installed version (fill in) | Date (fill in) |
|---|---|---|---|
| Git for Windows | 2.56.1 | | |
| Eclipse Temurin JDK 17 | 17.0.21+9 | | |
| PowerShell 7 | 7.6 or later | | |
| Android Studio (android) | Rabbit 2 (2026.2.2), or from Quail 2 (2026.1.2) on | | |
| Android SDK Platform (android) | API level 37 | | |
| Android SDK Build-Tools (android) | 36.0.0 | | |
| Android SDK Platform-Tools (android) | 37.0.1 | | |
| uv (data-platform, ai-ml) | 0.13.7 | | |
| Python (data-platform, ai-ml) | 3.12 | | |
| An unavailable artifact or tool | none expected | | |

Record also the operating system version and any tool or artifact that is unavailable to you ([role onboarding](ROLE_ONBOARDING.md)).

### Android lead verification (Windows 11)

Versions on the `android` lead's workstation, recorded 2026-12-30. `./gradlew assembleDebug` and `./gradlew testDebugUnitTest` succeeded there on that date. This record does not say which install steps were used, so they stay open above.

- **Operating system:** Windows 11 Pro for Workstations 10.0.26100
- **Not recorded:** none

| Tool | Expected version | Installed version | Date |
|---|---|---|---|
| Git for Windows | 2.56.1 | 2.56.1.windows.1 | 2026-12-30 |
| Eclipse Temurin JDK 17 | 17.0.21+9 | 17.0.21+9 (Eclipse Adoptium) | 2026-12-30 |
| PowerShell 7 | 7.6 or later | 7.7.1 | 2026-12-30 |
| Android Studio | Rabbit 2 (2026.2.2), or from Quail 2 (2026.1.2) on | 2026.2.3 (build AI-262.10968.63.2623.17261753) | 2026-12-30 |
| Android SDK Platform | API level 37 | android-37.0 | 2026-12-30 |
| Android SDK Build-Tools | 36.0.0 | 36.0.0 | 2026-12-30 |
| Android SDK Platform-Tools (`adb`) | 37.0.1 | 37.0.3-16887417 | 2026-12-30 |
| Gradle (wrapper) | 9.6.0 | 9.6.0 | 2026-12-30 |

## First run: the Gradle wrapper

The wrapper scripts and the wrapper jar are made by a tool, checked in and never written by hand. The repository has them: `gradlew`, `gradlew.bat` and `gradle/wrapper/gradle-wrapper.jar`. Everyone uses `gradlew` and `gradlew.bat`, and no installed Gradle is needed.

Check the wrapper (open: no output of this command is on record; a copy of it settles it):

```powershell
./gradlew --version
```

It should report Gradle 9.6.0 and JDK 17.

When Gradle 9.6.0 is not yet in the Gradle user home (`GRADLE_USER_HOME`), `./gradlew` downloads it there first, so the first run needs a network connection; later runs reuse it while the distribution address in `gradle/wrapper/gradle-wrapper.properties` stays the same. Gradle fails the build if a new download does not match the sha256 in that file ([Gradle Wrapper](https://docs.gradle.org/9.6.0/userguide/gradle_wrapper.html)).

### Files Gradle makes for the build

The dependency verification metadata, `gradle/verification-metadata.xml`, is made by Gradle and checked in. A new member does not write it. It is written again only when the build's dependencies change (open: no run of this command is on record here; the next change of a dependency settles it):

```powershell
./gradlew --write-verification-metadata sha256 help
```

The verification command comes from Gradle's [dependency verification documentation](https://docs.gradle.org/9.0.0/userguide/dependency_verification.html) for Gradle 9.0.0; open: the form for 9.6.0. The next run of the command settles it.

The repository has no Gradle dependency lock file yet. The command that writes the Gradle dependency lock file uses Gradle's write-locks option; open: the exact command. The first lock file settles it.

### Only when the Gradle version changes

A new member skips this part. The Gradle version is changed by running the wrapper task through the checked-in wrapper, with the new version and its published sha256 from Gradle's [release checksums](https://gradle.org/release-checksums/) page. For Gradle 9.6.0, from the repository root (open: no run is on record here; the next change of the Gradle version settles it):

```powershell
./gradlew :wrapper --gradle-version 9.6.0 --distribution-type bin --gradle-distribution-sha256-sum bbaeb2fef8710818cf0e261201dab964c572f92b942812df0c3620d62a529a01
```

Then run the same command a second time. Gradle's ["Gradle Wrapper"](https://docs.gradle.org/9.6.0/userguide/gradle_wrapper.html) page gives the reason: the first run updates `gradle/wrapper/gradle-wrapper.properties` only, and leaves the wrapper itself in `gradle/wrapper/gradle-wrapper.jar` untouched. The second run brings all the wrapper files up to date, `gradlew` and `gradlew.bat` among them. After the second run, the settings in `gradle/wrapper/gradle-wrapper.properties` must equal the values in the command.

## First build, test and check commands

Run the Gradle commands from the repository root and the Python commands from the `ml` folder. They are the commands that CI runs ([CI workflows](../../.github/workflows/README.md)), except the first one: CI runs its two tasks in two jobs. The lists leave out the steps for `ml/training`, which stand with the other [local commands](../../.github/workflows/README.md#commands-to-run-locally) on that page. The checks that a pull request into `dev` or `main` must pass are listed in [required checks](REQUIRED_CHECKS.md).

First build and unit tests:

```powershell
./gradlew assembleDebug testDebugUnitTest
```

The checks of the `android` role, one command for each CI job (`android-build`, `android-unit-tests`, `android-static-analysis`), as CI runs them:

```powershell
./gradlew assembleDebug assembleDebugAndroidTest
./gradlew testDebugUnitTest :contracts:test :build-logic:test createDebugUnitTestCoverageReport
./gradlew ktlintCheck lintDebug
```

`assembleDebugAndroidTest` compiles the device tests; they run by hand on a physical device (see [Physical device setup](#physical-device-setup)). ktlint checks the format of Kotlin files and Android Lint checks Android code. detekt is added later, as the [build-logic README](../../build-logic/README.md) says; no command here runs it.

The KDoc check, a step of `python-checks`, from the repository root: `python scripts/validation/check_kdoc.py app/src/main modules/android/discovery/src/main modules/android/evidence/src/main modules/android/evidence-export/src/main modules/android/interests/src/main modules/android/jurisdictions/src/main modules/android/notifications/src/main build-logic contracts`. It also reads the Kotlin that a Gradle build leaves under `build/`, so run it on a tree without build output.

The Python checks (the job `python-checks`), from the `ml` folder. The job checks `ml/`, which the `ai-ml` role owns, the `data-platform` role's `connectors/` and `modules/data/` folders, and the shared `scripts/` folder:

```powershell
uv sync --locked
uv run ruff check . ../scripts
uv run ruff format --check . ../scripts
uv run ruff check ../connectors ../modules/data
uv run ruff format --check ../connectors ../modules/data
uv run pytest --cov --cov-branch --cov-report=term-missing
uv run pytest ../scripts/validation/tests
uv run --locked --extra connectors pytest ../connectors ../modules/data
```

Ruff checks style and format and pytest runs the tests. CI runs all of these commands as written. There is no coverage threshold.

The checks every member can run before a pull request (the jobs `commit-messages`, `commit-format` and `secret-scan`), from the repository root. `<base>` is the commit before the range and `<head>` is the last commit of the range:

```powershell
python scripts/validation/check_commit_messages.py --rule closing-keyword <base> <head>
python scripts/validation/check_commit_messages.py --rule format <base> <head>
gitleaks git --config .gitleaks.toml --redact --no-banner .
gitleaks dir --config .gitleaks.toml --redact --no-banner .
```

The first two run the commit-message script, which uses only the standard library. The last two run the Gitleaks command-line program, installed for your system at the release the [CI workflow notes](../../.github/workflows/README.md) name; how to install it on Windows is open: the first install there settles it.

## Physical device setup

Device tests are required: at least one designated tester needs a physical Android device, and an emulator-only result does not establish device readiness ([Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md)). This section is part of the `android` role's setup. Open: no run of the steps is on record here. The first device setup that is written down settles it.

1. Turn on developer options: on the device, tap the Build Number option seven times until you see the message "You are now a developer!" ([Configure on-device developer options](https://developer.android.com/studio/debug/dev-options)).
2. Turn on USB debugging: open the Settings app, select Developer options, and turn on USB debugging if it is offered ([Run apps on a hardware device](https://developer.android.com/studio/run/device)).
3. On Windows, install a USB driver for ADB if your device needs one. The device page above describes it; the page for each manufacturer's driver is not referenced here, and finding it is open: the first device that needs one settles it.
4. Optional wireless debugging: Android 11 and higher can deploy and debug over Wi-Fi once the device is paired with the computer using a pairing code ([Run apps on a hardware device](https://developer.android.com/studio/run/device)).
5. Check that the device appears in Android Studio's device list. Open: the printed text. The first device setup that is written down settles it.

## Local files the repository never holds

Files such as `local.properties`, keystores (`*.jks`, `*.keystore`, `*.p12`), key and certificate files, `.env` files other than `.env.example`, API keys, tokens and passwords stay on your machine and are never committed. The repository's ignore rules cover these names. The rules, and what to do if a secret is committed or shown, are in the [security decisions](../security/README.md).

## Later, per role

These tools do not affect the initial setup. Each is the owning role's first action item, and each is added under the "Adding a tool, package or dependency" rule of [`governance/CODING_STANDARDS.md`](../../governance/CODING_STANDARDS.md#adding-a-tool-package-or-dependency).

| Item | Role | The record that decides it |
|---|---|---|
| The on-device engine | `ai-ml` | [ADR-0004](../adr/0004-inference-runtime.md), by its device test |
| Room and KSP | the role named in the first feature ticket that needs them | that ticket; [ownership and coverage](OWNERSHIP_AND_COVERAGE.md) |
| Dependency injection | the role named in the ticket, under the same rule | that ticket; [ownership and coverage](OWNERSHIP_AND_COVERAGE.md) |
| The Open States key | `data-platform` | kept as the [security decisions](../security/README.md) say, and never in the repository |
| The launcher icon | `android` | a product asset |

## Other systems

The project documents name Windows 10 and 11 with PowerShell 7 for development. Other systems are added only if a member needs one, and then this guide gets a section for it.

Enforcement: The commands run in the clean-clone check before a release; the first lead's setup is the test.
