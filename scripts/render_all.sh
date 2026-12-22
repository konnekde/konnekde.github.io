#!/usr/bin/env bash
# Render every project page, as the workflow "Render project pages" does.
#
# usage: scripts/render_all.sh [GUIDE]
#
# GUIDE is the page that konnekde/api-guidelines renders itself (python3 render/render.py there writes it to
# target/index.html). Without it, or when the file does not exist, the api-guidelines page stays as it is.
# Set GITHUB_TOKEN to avoid GitHub's limit of 60 calls an hour.
set -euo pipefail
guide="$(realpath -m -- "${1:-/nonexistent}")"
cd "$(dirname "$0")/.."

python3 scripts/render_project.py fast-crap konnekde/fast-crap \
  --tagline "CRAP metric for Java, PHP, JavaScript and TypeScript" \
  --subtitle "Find the code that is risky to change: complex and badly tested." \
  --description "fast-crap is the CRAP metric for Java, PHP, JavaScript and TypeScript and a crap4j alternative: complexity plus test coverage, as a native binary, CLI jar and Maven plugin." \
  --keywords "CRAP metric, crap4j, crap4j alternative, change risk anti-patterns, cyclomatic complexity, code coverage, JaCoCo, Clover, Cobertura, Istanbul, Java, PHP, PHPUnit, JavaScript, TypeScript, Vue, Vitest, Jest, Maven plugin, static analysis, code quality, technical debt" \
  --category DeveloperApplication --subcategory "Static code analysis" \
  --platform "Linux, macOS, Windows" \
  --requirements "None for the native binaries; Java 21 or newer for the jar and the Maven plugin" \
  --language Java --runtime "Native binary or Java 21+" \
  --get-started user-content-installation --closing-heading "Try {name} on your code" \
  --registry "Maven Central" "https://central.sonatype.com/artifact/tech.konnek.fast-crap/fast-crap-maven-plugin"

# No --registry yet: coherence is not on Maven Central. Add it after the first release.
python3 scripts/render_project.py coherence konnekde/coherence \
  --tagline "find competing ways to do one job in Java code" \
  --subtitle "See where your Java code does one job in competing ways, and stop it from getting worse." \
  --description "Coherence measures how coherent a Java codebase is: competing ways to do one job, dependency magnets and change reach. With an HTML report and class map, as a CLI and Maven plugin." \
  --keywords "coherence, decoherence, Java, code quality, software architecture, coupling, fan-in, fan-out, technical debt, code metrics, static analysis, class map, Maven plugin" \
  --category DeveloperApplication --subcategory "Static code analysis" \
  --platform "Any (Java 21+)" --requirements "Java 21, Maven and git" --language Java --runtime "Java 21+" \
  --get-started user-content-build-and-install --closing-heading "Try {name} on your code"

python3 scripts/render_project.py suitecrm-webhook-addon konnekde/suitecrm-webhook-addon \
  --tagline "SuiteCRM 8 and 7.15 webhooks for konnek" \
  --subtitle "Start a konnektor in konnek whenever something happens to a record in SuiteCRM." \
  --description "suitecrm-webhook-addon is a SuiteCRM 8 and 7.15 add-on that sends a signed JSON message to konnek whenever a record is created, updated, deleted, linked or unlinked. Install it with the Module Loader." \
  --keywords "SuiteCRM, SuiteCRM 8, SuiteCRM 7.15, SuiteCRM 7, SuiteCRM webhook, SuiteCRM add-on, SuiteCRM integration, webhooks, Module Loader, logic hooks, HMAC-SHA256, konnek, konnektor, PHP" \
  --category BusinessApplication --subcategory "CRM integration" \
  --platform "Any (SuiteCRM 8 or 7.15 Community Edition)" \
  --requirements "SuiteCRM 8 or 7.15 (Community Edition) with PHP 8.2 or newer, PHP curl and exec() enabled" \
  --language PHP --runtime "PHP 8.2+ (SuiteCRM 8 or 7.15)" \
  --get-started user-content-1-install-the-add-on --closing-heading "Try {name} in SuiteCRM"

python3 scripts/render_project.py video-skill konnekde/video-skill \
  --tagline "narrated explainer videos with Claude Code" \
  --subtitle "Turn a text and your own pictures into a narrated, animated explainer video." \
  --description "video-skill is a Claude Code plugin that turns a text and your own pictures into narrated, animated explainer videos in landscape and portrait, with a local AI voice or Mistral Studio." \
  --keywords "Claude Code plugin, Claude Code skill, explainer video, AI video, animated video, text to speech, AI voice, Qwen3-TTS, Mistral, Voxtral, YouTube, Instagram, LinkedIn, TikTok, subtitles" \
  --category MultimediaApplication --subcategory "Video creation" \
  --platform "Linux (macOS and Windows with WSL are untested)" \
  --requirements "Claude Code and Python 3.9 or newer; Node.js 22 or newer for voices from Mistral Studio" \
  --language Python --runtime "Claude Code with Python 3.9+" \
  --get-started user-content-install --closing-heading "Make your first video"

if [ -f "$guide" ]; then
  python3 scripts/render_guide.py api-guidelines konnekde/api-guidelines "$guide" \
    --tagline "rules for the API of a small SaaS product" \
    --subtitle "Rules for the API of a small SaaS product, each with its source and an example." \
    --description "The konnek API guide: must, should and don't rules for the API of a small SaaS product, from errors and webhooks to versioning and security, each with its source and an example." \
    --keywords "API guidelines, API design rules, REST API, API style guide, API security, webhooks, webhook signature, OAuth, API keys, idempotency, pagination, versioning, OWASP, SaaS" \
    --get-started guide --closing-heading "Use the rules for your own API"
else
  echo "api-guidelines: skipped, no rendered guide at $guide"
fi
