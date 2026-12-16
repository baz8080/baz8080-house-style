# Java

Adds to `general.md`. Everything there applies.

## Tools

- **google-java-format**, in AOSP style (four-space indents), owns layout, through the Spotless
  Gradle plugin. Its line length is 100 and can't be changed. `./gradlew spotlessApply` formats;
  `./gradlew build` checks the format, through `spotlessCheck`.
- Spotless is set up once, in the root build file, for every subproject. Both versions live in
  `gradle/libs.versions.toml`, with a library entry for google-java-format so Dependabot sees its
  releases:

  ```kotlin
  plugins {
      alias(libs.plugins.spotless) apply false
  }

  subprojects {
      apply(plugin = "com.diffplug.spotless")
      extensions.configure<com.diffplug.gradle.spotless.SpotlessExtension> {
          java { googleJavaFormat(libs.google.java.format.get().version).aosp() }
      }
  }
  ```

- Before anything ships: `./gradlew spotlessApply build`.

## Default tools

One tool per job, for every Java project. A project that picks another says why in an owner's
rule.

- **Build:** Gradle with `.kts` build files and the Gradle wrapper committed. Library versions
  live in `gradle/libs.versions.toml`, which Dependabot watches.
- **Version:** an LTS Java, the newest the repo's libraries support, set once in the root build
  file through the Gradle toolchain (`toolchain.languageVersion`) and `options.release`.
- **Tests:** JUnit 5 (Jupiter). Test helpers that several modules share go in
  `java-test-fixtures`, not copied between test folders.
- **HTTP:** `java.net.http.HttpClient`. **JSON:** Jackson, declared in the build even where
  another library already brings it in.
- **Lint:** no Checkstyle, PMD or SpotBugs; the formatter and review cover it.

## Rules particular to Java

- A one-letter name is fine in a lambda that fits on one line: `.map(x -> x.id())`. A lambda
  whose body opens a block names its parameters.
- `catch (IOException error)`, never `catch (IOException e)`.
- A data-carrying type is a `record` with named components, not an array or a `Map` that travels
  beyond one function (general 2).
- `var` where the type is plain on the right-hand side (`var places = new ArrayList<Place>()`),
  and the type written out where it isn't.
- No Javadoc on a test whose name already says what it asserts, and none on a method whose name
  and signature already say it.
- Shared helpers live in one class per module, or the class whose job they belong to, listed in
  the repo's `docs/code-style.md`.
- The shared style check does not read Java yet: follow general 1 by hand.
