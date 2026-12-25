# Engine versions: known flaws, and what an upgrade from 4.5.2 to 4.7.0 takes

Synthetic lab. Not a client system. Every result here comes from the lab on one PC, with synthetic data.

The lab runs three interface engines, one at a time:

| Engine | Role in the lab | Where it comes from |
|---|---|---|
| Open Integration Engine 4.7.0 | the lab's engine | built here from the project's v4.7.0 release file, pinned by checksum |
| Open Integration Engine 4.5.2 | version test and upgrade rehearsal only | the project's own image |
| Mirth Connect 3.12.0 | version test only | NextGen's own image, from 2021 |

Open Integration Engine is the open-source fork of Mirth Connect.

## Sources read

Sources 1 to 3 were read on 12 December 2026, and sources 4 to 6 on 13 December 2026. The text below is in our own words.

1. Open Integration Engine 4.7.0 release notes: https://github.com/OpenIntegrationEngine/engine/releases/tag/v4.7.0
2. CISA medical advisory ICSMA-26-253-01, "NextGen Healthcare Mirth Connect", 10 September 2026: https://www.cisa.gov/news-events/ics-medical-advisories/icsma-26-253-01
3. CVE-2023-43208: the NVD record (https://nvd.nist.gov/vuln/detail/CVE-2023-43208) and its entry in CISA's Known Exploited Vulnerabilities catalog, catalog version 2026.12.11.

4. CISA medical advisory ICSMA-26-335-01, "Nextgen Healthcare Mirth Connect (Update A)", first published 1 December 2026, revised 10 December 2026. Read as CISA's own machine-readable copy: https://raw.githubusercontent.com/cisagov/CSAF/develop/csaf_files/OT/white/2026/icsma-26-335-01.json (the web page is https://www.cisa.gov/news-events/ics-medical-advisories/icsma-26-335-01).
5. The CVE records of that advisory's three flaws, CVE-2026-128050, CVE-2026-128061 and CVE-2026-128062, from the CVE program's own service: https://cveawg.mitre.org/api/cve/CVE-2026-128050 (and the same address for the other two).
6. The CVE records of CVE-2026-78224, CVE-2026-82578 and CVE-2026-82583, from the same service. On 12 December these pages did not load; on 13 December they did. They agree with what this page already said from sources 1 and 2: Mirth Connect 4.7.1 and earlier affected, 4.7.2 not affected, and the same scores.

Not read: the Open Integration Engine 4.6.1 release notes, and NVD's pages for the six 2026 records.

## Known flaws in each version

| Flaw | What it is | Severity (source) | 3.12.0 | 4.5.2 | 4.7.0 |
|---|---|---|---|---|---|
| CVE-2023-43208 | A request from someone with no login can run code on the engine's server. | 9.8, critical (NVD) | affected | not affected | not affected |
| CVE-2026-82583 | A logged-in user can run their own SQL through the Database Connector's table lookup. | 8.3, high (CISA) | affected | affected | fixed |
| CVE-2026-78224 | An XSLT step reads outside files or addresses named inside a message (external entities). | 8.2, high (CISA) | affected | affected | fixed |
| CVE-2026-82578 | XML batch splitting by XPath reads outside files or addresses named inside a message. | 7.5, high (CISA) | affected | affected | fixed |
| CVE-2026-128050 | A new install whose default admin password was never changed, with its API port reachable: anyone can log in and create channels that run scripts on the server. | 9.8, critical (CISA) | affected | affected | not listed as affected |
| CVE-2026-128062 | A default install sets no minimum length or character rules for passwords. | 6.5, medium (CISA) | affected | affected | not listed as affected |
| CVE-2026-128061 | Keystore passwords that the administrator did not set stay at their default values. | 6.4, medium (CISA) | affected | not listed | not listed |

How each cell is known:

- **CVE-2023-43208.** The NVD record says Mirth Connect before 4.4.1 is affected. So 3.12.0 is affected, and 4.5.2 and 4.7.0 are later than the fix. CISA added it to the Known Exploited Vulnerabilities catalog on 20 May 2024, and marks it as used in ransomware campaigns. This is why the lab stops Mirth Connect 3.12.0 as soon as its test ends.
- **The three flaws of advisory ICSMA-26-253-01 (September 2026).** That advisory lists Mirth Connect 4.7.1 and earlier as affected, and names NextGen's fix as Mirth Connect 4.7.2. The Open Integration Engine 4.7.0 release notes say 4.7.0 includes the fixes for the same three. The notes do not give Open Integration Engine's own affected range. We mark 4.5.2 as affected because it is the older release of the same code. We did not test the flaws.
- **CISA reports no known public exploitation** of those three, as of that advisory's date.
- **The three flaws of advisory ICSMA-26-335-01 (1 December 2026).** The advisory and the CVE records list, as affected:
  - CVE-2026-128050 (default login): Mirth Connect before 4.7.0, and Open Integration Engine 4.6.0 and earlier. For Open Integration Engine the advisory says to update to 4.6.1. For Mirth Connect it says the flaw was addressed in 4.7.0. It is the critical one. It applies when the default admin password was left unchanged and the API port can be reached.
  - CVE-2026-128062 (no password rules): Open Integration Engine 4.6.0 and earlier, and Mirth Connect 4.7.1 and earlier.
  - CVE-2026-128061 (default keystore passwords): Mirth Connect 4.7.1 and earlier, and for Mirth Connect only in its official Docker image. Open Integration Engine is not listed.
  - For the two medium flaws the sources disagree with themselves about Mirth Connect: the affected range ends at 4.7.1, and the fix text names 4.7.0. This page does not settle that.
  - The advisory also lists a third product built on the same code, BridgeLink before 26.3.1. The lab does not run it.
  - So Mirth Connect 3.12.0 is in the affected range of all three, and Open Integration Engine 4.5.2 of the first two. Open Integration Engine 4.7.0 is later than the range the advisory lists. We did not test the flaws. CISA reports no known public exploitation of them, as of the advisory's date.
- **What the lab does about the default login.** The lab generates every password into `lab/.env`: the engine's admin password, its two keystore passwords and its database password. On every start, `lab/engine/configure.py` tries the well-known default login. If it works (it does on a new 3.12.0 or 4.5.2 database), the script replaces the password at once. It then tries the default login again from a new session and stops the set-up if that login still works. Engine 4.7.0 never starts with the default login: its first admin password is the generated one. The lab does not set password length rules in the engine. Whether the 3.12.0 image took the generated keystore passwords was not checked. All three engines listen on 127.0.0.1 only.
- **4.7.0 is not flaw-free.** Its release notes list five advisories in bundled libraries that 4.7.0 still ships with: CVE-2026-107314 and CVE-2026-107315 (the PostgreSQL driver), CVE-2026-89407 and CVE-2026-89425 (Jackson), and GHSA-hcjv-f5jh-r55v (the PostgreSQL driver). A site should read that list against how it uses the engine.
- 4.7.0 also upgrades bundled libraries. The release notes count 45 library flaws fixed that way, on top of the three in the engine's own code.

Both older engines stay version-test targets only. Run them only through `lab\test-versions.ps1` and `lab\upgrade-rehearsal.ps1`, only on 127.0.0.1, and only with synthetic data.

## What a site must handle to go from 4.5.2 to 4.7.0

From the release notes. The middle column says whether the lab's rehearsal met the item.

| Item | Met in the lab? | What a site does |
|---|---|---|
| **Java 17 is the minimum** (since 4.6.0). | Yes. Both lab images run Java 17. | Check the server's Java before the upgrade. The 4.7.0 installers bundle Java 21. |
| **No default admin login on a new database.** A new 4.7.0 database no longer starts with the well-known login. | Yes. The lab gives 4.7.0 a generated password at first start. | An upgrade that keeps its database keeps its users. A site that still has the default login should change it before the upgrade, not rely on the upgrade to remove it. A new install must set `server.initialadminpassword`, or read the generated password from the first start's log. |
| **Password rules are stricter by default**: 15 characters at least, lockout after repeated failures. | Not met. The lab's passwords are 32 characters. | Existing configuration files are not rewritten. Check scripts and service accounts that log in to the API. |
| **Logins are not case-sensitive by default** (since 4.6.0). | Not met. | Check for two users whose names differ only by case. |
| **DOCTYPE is refused** in the input to XSLT steps, to XML batch splitting, and to the strict XML parser for HL7 v2. | Not met. The lab's channels use none of the three. | Find channels that use an XSLT step, XML batch splitting or the strict parser. Test them with real-shaped messages. A feed that sends a DOCTYPE will now fail. |
| **Xerces and xml-apis are gone** (since 4.6.0). | Not met. | Check custom Java code and code templates that name those classes. |
| **The Microsoft SQL Server driver now encrypts by default.** An engine whose own database is SQL Server can fail at start with a certificate error. | Not met. The lab uses PostgreSQL. | Give the database server a certificate the engine trusts. The release notes also name a setting that skips the check; that trades the error for no check at all. Channels that read or write SQL Server need the same test. |
| **The PostgreSQL driver is newer** (42.7.12). | Yes, with no change needed. | Nothing found. |
| **"Select with limit" is ignored** in the database driver settings. | Not met. | Check custom database drivers in `dbdrivers.xml`. |
| **HTTP Listener header size** has a new setting. A bad value stops the connector. | Not met. The lab has no HTTP Listener. | Check HTTP Listener channels after the upgrade. |
| **Removed**: `oieserver.ps1`, and the per-extension web-start address. | Not met. | Check start-up scripts that call them. |
| **Channel exports.** The release notes do not mention them. | Tested. See below. | Export every channel before the upgrade and keep the files. Import goes forward only. |

"Not met" means the lab has no channel or setting of that kind, so the rehearsal says nothing about it. It does not mean the item is safe.

## What the lab found

### An import that answers 200 is not an import

**Mirth Connect 3.12.0 answered HTTP 200 to channel exports saved by engine 4.7.0, and stored empty, invalid channels.** Each one was stored as an empty channel with the description "This channel is invalid". Nothing was deployed. The API call reported no error.

So an engine reads exports from its own version and from older ones. It does not read a newer engine's export, and it may not say so. Engine 4.5.2 did load exports saved by 4.7.0.

What the lab does about it:

- **The lab never trusts a 200 on import.** After every import, `lab/engine/configure.py` reads each channel back from the engine and compares its ID, name, source and destinations with the file it sent. After the deploy it checks that every channel is deployed and started, and every destination with it. If any check fails, setup stops with the channel's name. `tests/test_lab_configure.py` holds this in place, with the empty-channel case as a test.
- **The lab commits one set of exports, saved by Mirth Connect 3.12.0**, the oldest engine it tests. All three engines load that set.

For a site, this is the main lesson of the rehearsal: after any import, look at the channel itself, deployed and started. Do not read the import's answer as proof.

### The upgrade rehearsal

`lab\upgrade-rehearsal.ps1` starts engine 4.5.2, loads the lab's four channels, and saves that engine's own exports. It then starts engine 4.7.0 on its own database, imports the 4.5.2 exports, and runs connection test C1 (a full synthetic day) on two seeds.

Result, 12 December 2026, synthetic data:

| Step | Result |
|---|---|
| Engine 4.5.2 loads the lab's four channels and saves its own exports | done; 4 exports |
| Engine 4.7.0 imports the 4.5.2 exports | 4 of 4 channels stored as sent, deployed and started, with every destination started |
| C1 on 4.7.0 with the imported channels, seed 1 | pass: 60 of 60 messages acknowledged, 120 of 120 rows at the monitor, none lost, none doubled |
| C1 on 4.7.0 with the imported channels, seed 2 | pass: 60 of 60 messages acknowledged, 120 of 120 rows at the monitor, none lost, none doubled |

Nothing broke. What differed:

- **The export files.** Against the lab's committed exports (saved by Mirth Connect 3.12.0), the 4.5.2 exports differ in two ways only: the version label on each element, and two settings 4.5.2 adds to each channel (`encryptAttachments` and `encryptCustomMetaData`, both false). Engine 4.7.0 took them as they were.
- **The default admin login.** It did not work on either engine in this run, because the lab's setup had already replaced it on 4.5.2 and 4.7.0 never has it. The setup script checks this on every start.
- **DOCTYPE handling and database drivers.** Not exercised. The lab's channels have no XSLT step and no XML batch splitting, and the lab's database is PostgreSQL. The table above lists them as "not met".
- **Timings.** The engine's acknowledgment to the sender was alike on the imported channels: median 62 ms and 47 ms on the two seeds (the PC's timer has about 16 ms resolution).

What the rehearsal does not cover: it moves channels to a new 4.7.0 engine. It does not upgrade a 4.5.2 database in place, so it says nothing about the database migration, stored messages, users, alerts, code templates, or global scripts. A real upgrade needs a rehearsal on a copy of the site's own database.

### What was the same on all three engines

The REST API calls the lab uses, the channel settings, the TLS sidecar and the data pruner calls worked unchanged on Mirth Connect 3.12.0, engine 4.5.2 and engine 4.7.0. The version test (C9) runs C1, C2, C3, C5 and C6 on each engine, on two seeds. Its results are in `docs/lab/engine.md`.

## A sample upgrade checklist

This is what the rehearsal suggests, as a starting list. It is a sample, not advice for a given site.

1. List what the site uses: Java version, the engine's database, XSLT steps, XML batch splitting, the strict HL7 parser, HTTP Listeners, custom Java code, custom database drivers, start-up scripts.
2. Check the admin login. Change a default one now.
3. Export every channel, code template and global script. Keep the files.
4. Restore a copy of the engine's database on a test server. Upgrade the copy first.
5. After the upgrade, check every channel: stored as before, deployed, started, every destination started. Do not rely on the import's or the upgrade's own answer.
6. Send test messages through every channel, including one with a DOCTYPE if any feed might send one.
7. Compare message counts and acknowledgment times with the old engine.
8. Keep the old server until the new one has run a full business cycle.
