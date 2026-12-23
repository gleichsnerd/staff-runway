# Upgrade preflight

Before adopting a build, run `python3 -B upgrade_doctor.py < upgrade.example.json` from its checkout, or `hermes -p lead runway-upgrade-doctor < upgrade.example.json` with the candidate enabled in an isolated profile. The example is synthetic, not evidence about your installation. Repeat with reviewed, minimized local inputs. Resolve findings before promotion, then rerun. This supplements, not replaces, Hermes Plugin Doctor.

Run `python3 -B upgrade_doctor.py` with one selected UTF-8 JSON object on stdin (256 KiB maximum; no duplicate keys). Provide `version` from the verified target, `contract` from a fresh planning brief, `decision` from plannerDecision on the synthetic example proposal, `agents`, `planner` and `watch` as authorized plain text, and `settled` as a list of verified closed item slugs. Use null for absent RC3 fields only after a successful probe. Missing evidence is not a successful probe. See `test_upgrade_doctor.py` for fixtures.

Exit 0: no matching warning; 1: review findings; 2: invalid input. Line 0 means a document-wide check. The report is private and never authorizes an upgrade. These are English pattern checks for RC3 and RC4, not a semantic proof. Verify findings against their sources. Never pipe an entire profile or jobs database into this command.

## Ask for planning advice

Adopt the contract paragraph in `coordinator.txt` once. Replace any frozen pre-RC4 script copy with the candidate brief after review, or retain a wrapper that already loads the installed copy. The script follows the trusted profile plugin on each fresh pass. Keep the installation and scripts writable only by the coordinator. A compatible update needs no new prompt. Incompatible contracts require review. A missing contract disables this integration, not ordinary capacity checks.

**Release gate:** In a disposable home only, install and enable the exact candidate as in [the operator guide](OPERATIONS.md#install), with the scripts directory and an empty state directory. Set `HERMES_HOME` to that disposable root, unset `HERMES_PROFILE`, mark the root with an empty `.disposable-planner-test` file and run `python3 -B check_planner.py` from the checkout using the host Hermes CLI on PATH. Require all five outcomes, the full suite and Plugin Doctor. This checks the installed decision path, not a model's compliance; separately verify a scheduled disposition before declaring live adoption.

Run `hermes -p "$PROFILE" runway-advise < advice.example.json` with plugin CLI support, or use the standalone command above. The example returns `propose` with reason `blocked-proposal-only`. [Input and recovery rules](ADVICE.md) explain how to use the result. Keep snapshots local. A successful exit means the input was processed, not that any work was approved.
