# Sample prompts: 3 of the 100 SWE-bench-Live tasks

## c-ares__c-ares-1197 (c)

### Original

v1.34.6 regression: ares_fetch_connection rejects connections when consec_failures > 0, causing UDP socket exhaustion under load
A regression introduced in v1.34.6 (via #1032) causes c-ares to open a new UDP
socket for every DNS query when the DNS server has any consecutive failures,
instead of reusing existing connections. Under real-world load this produces a
235x increase in UDP socket usage.

## Versions affected

- **v1.34.5**: working correctly (baseline)
- **v1.34.6**: broken (regression introduced via #1032)


node: 22.22.2-bookworm result:
<img width="643" height="201" alt="Image" src="https://github.com/user-attachments/assets/5ab1ed68-749e-4fe7-aba4-5884f2dacca9" />


node:22.21.1-bookworm result:
<img width="636" height="226" alt="Image" src="https://github.com/user-attachments/assets/3f250c4f-6820-453b-8776-6e22283c5149" />

Metric | Node 22.21.1 | Node 22.22.2 | Delta
-- | -- | -- | --
Peak sockets | 13 (+7) | 1,651 (+1,645) | 235x more sockets
Amplification | 4.30x | 4.76x | +11%
Packets OUT | 26,866 | 29,744 | +11%
Packets IN | 14,388 | 13,490 | -6% (more drops)


## Root cause

Commit db67e35 in #1032 added the following guard to `ares_fetch_connection()`:

```c
if (conn->server->consec_failures > 0) {
  return NULL;
}







### Typo edits (5)
- `rejects` → `reject`
- `causing` → `acusing`
- `Under` → `Underr`
- `Node` → `Noed`
- `sockets ⏎ Amplification` → `saockets ⏎ Amplification`

### Brain dump

So, uh, I've got a regression I want you to look at in c-ares, um, I think it showed up in v1.34.6, like via #1032, and basically `ares_fetch_connection()` is, ah, rejecting connections when consec_failures is greater than 0, so yeah, that ends up causing UDP socket exhaustion under load. I mean, c-ares opens a new UDP socket for every DNS query when the DNS server has any consecutive failures, um, instead of reusing the existing connections. And under real-world load that gives a 235x increase in UDP socket usage, which is... hmm, a lot.

So for versions, uh, **v1.34.5** is working correctly, that's like the baseline, and **v1.34.6** is the broken one, you know, the regression came in via #1032.

Now I tested with Node, um, so the node: 22.22.2-bookworm result: is this one <img width="643" height="201" alt="Image" src="https://github.com/user-attachments/assets/5ab1ed68-749e-4fe7-aba4-5884f2dacca9" /> and then the node:22.21.1-bookworm result: is this, uh, this one <img width="636" height="226" alt="Image" src="https://github.com/user-attachments/assets/3f250c4f-6820-453b-8776-6e22283c5149" />

And the numbers, ah, comparing Node 22.21.1 to Node 22.22.2, so peak sockets are 13 (+7) versus 1,651 (+1,645), that's 235x more sockets. Amplification goes from 4.30x to 4.76x, so like +11%. Packets OUT go from 26,866 to 29,744, um, also +11%. And Packets IN go from 14,388 to 13,490, so that's -6%, more drops I guess...

Okay so the root cause, I think, uh, well, commit db67e35 in #1032 added this guard to `ares_fetch_connection()`, here's the code:

```c
if (conn->server->consec_failures > 0) {
  return NULL;
}





```

So yeah, um, can you take a look and fix this? What do you think?

## duckdb__duckdb-23634 (cpp)

### Original

Total string length records incorrectly
### What happens?

DuckDB supports `stats` function to get column stats from a table, but for string type, its total length doesn't seem to be recorded correctly.

### To Reproduce

```sql
memory D PRAGMA force_compression='dictionary';
memory D ATTACH '/tmp/issue_jul_6.db' as db;
memory D USE db;
db D CREATE TABLE t (s VARCHAR);
db D INSERT INTO t SELECT 'hello' FROM range(10000);
db D CHECKPOINT;
┌─────────┐
│ Success │
│ boolean │
└─────────┘
  0 rows 

-- Should be 5000 bytes, instead of 5 bytes.
db D select s.total_string_length from (select stats(s) s from t limit 1);
┌─────────────────────┐
│ total_string_length │
│       variant       │
├─────────────────────┤
│ 5                   │
└─────────────────────┘
```

### OS:

macos

### DuckDB Version:

a81547b43c56c671a7ad1a636f83886713efdd8a

### DuckDB Client:

SQL

### Hardware:

_No response_

### Full Name:

dentiny

### Affiliation:

N/A

### Did you include all relevant configuration (e.g., CPU architecture, Linux distribution) to reproduce the issue?

- [x] Yes, I have

### Did you include all code required to reproduce the issue?

- [x] Yes, I have

### Did you include all relevant data sets for reproducing the issue?

Yes


### Typo edits (7)
- `doesn't` → `doesnt`
- `recorded` → `recoredd`
- `Name: ⏎  ⏎ dentiny ⏎  ⏎ ###` → `Name: ⏎  ⏎ dentin ⏎  ⏎ ###`
- `reproduce` → `reprkduce`
- `I` → `i`
- `reproduce` → `reprfoduce`
- `I` → `i`

### Brain dump

So uh, I'm running into something weird with DuckDB, like the total string length records incorrectly. DuckDB has this `stats` function that gets you column stats from a table, right, but for the string type, its total length just doesn't seem to be recorded correctly, I mean it looks wrong, hmm.

So yeah, here's what I ran, um, to reproduce it:

```sql
memory D PRAGMA force_compression='dictionary';
memory D ATTACH '/tmp/issue_jul_6.db' as db;
memory D USE db;
db D CREATE TABLE t (s VARCHAR);
db D INSERT INTO t SELECT 'hello' FROM range(10000);
db D CHECKPOINT;
┌─────────┐
│ Success │
│ boolean │
└─────────┘
  0 rows 

-- Should be 5000 bytes, instead of 5 bytes.
db D select s.total_string_length from (select stats(s) s from t limit 1);
┌─────────────────────┐
│ total_string_length │
│       variant       │
├─────────────────────┤
│ 5                   │
└─────────────────────┘
```

So like, the comment in there says it, uh, should be 5000 bytes, but instead I get 5 bytes... wait, that's the whole thing, ten thousand rows of 'hello' and I get 5.

For the setup, I'm on macos, um, and the DuckDB version is a81547b43c56c671a7ad1a636f83886713efdd8a. The client is SQL. Hardware I left as _No response_. My full name is dentiny, affiliation is N/A.

And, uh, the form asked "Did you include all relevant configuration (e.g., CPU architecture, Linux distribution) to reproduce the issue?" and I ticked [x] Yes, I have. Same for "Did you include all code required to reproduce the issue?", [x] Yes, I have. And for "Did you include all relevant data sets for reproducing the issue?", I just put Yes, so yeah.

Can you take a look and fix this? What do you think?

## JasperFx__wolverine-3642 (cs)

### Original

Store-aware overload of TryRebuildRegisteredProjectionAsync (last-resort transient rebuild)
## Context
CritterWatch rebuilds a registered projection that has no currently-live agent (an Inline/Live projection, or an async projection not currently distributed / paused) via the transient-rebuild fallback:

```csharp
foreach (var family in runtime.Services.GetServices<IEventSubscriptionAgentFamily>())
{
    if (await family.TryRebuildRegisteredProjectionAsync(shardIdentity, tenantId, cancellation))
        break;
}
```

`TryRebuildRegisteredProjectionAsync(shardIdentity, tenantId)` takes **no store argument** and walks every store the family manages. When the *same projection name* is registered in more than one store (e.g. a primary + an ancillary store) **and** neither has a live agent, this last-resort path cannot narrow the rebuild to the store the operator actually clicked — the store-scoped resolution that handles the live-agent case (CritterWatch #702) has nothing to hook into here.

## Ask
A store-aware overload — e.g. `TryRebuildRegisteredProjectionAsync(storeIdentity, shardIdentity, tenantId, ct)` — so a caller that knows which store's agent URI it resolved against can scope the transient rebuild to that store.

## Notes
- Narrow edge: only bites when a projection name is shared across stores **and** no live agent exists for it in either. The live-agent path is already store-scoped downstream.
- Referenced from CritterWatch #815 (Inline rebuild) as the one residual upstream limitation of that feature.


### Typo edits (5)
- `Context ⏎ CritterWatch` → `Contexy ⏎ CritterWatch`
- `than` → `tha`
- `resolved` → `resolve`
- `bites` → `bite`
- `across` → `acrkss`

### Brain dump

So, uh, I've got this thing with CritterWatch that I, um, want you to look at. It rebuilds a registered projection that has, like, no currently-live agent, so an Inline/Live projection, or uh, an async projection that's not currently distributed / paused, and it does that through the, ah, transient-rebuild fallback. I mean, here's what the code looks like...

```csharp
foreach (var family in runtime.Services.GetServices<IEventSubscriptionAgentFamily>())
{
    if (await family.TryRebuildRegisteredProjectionAsync(shardIdentity, tenantId, cancellation))
        break;
}
```

So the problem is, hmm, `TryRebuildRegisteredProjectionAsync(shardIdentity, tenantId)` takes **no store argument**, and it it just walks every store the family manages, you know. And um, when the *same projection name* is registered in more than one store, e.g. a primary + an ancillary store, **and** neither one has a live agent, like, this last-resort path can't, uh, narrow the rebuild down to the store the operator actually clicked. The store-scoped resolution that handles the live-agent case, that's CritterWatch #702, um, has nothing to hook into here... wait, yeah, nothing at all on this path I guess.

So what I'd like is, uh, a store-aware overload, like, e.g. `TryRebuildRegisteredProjectionAsync(storeIdentity, shardIdentity, tenantId, ct)`, so that a caller that, um, knows which store's agent URI it resolved against can scope the transient rebuild to that store, you know.

Also, ah, a couple of notes, I think. It's a pretty narrow edge, like, it only bites when a projection name is shared across stores **and** no live agent exists for it in either. The live-agent path is, uh, already store-scoped downstream. And um, this is referenced from CritterWatch #815 (Inline rebuild) as, like, the one residual upstream limitation of that feature. So yeah, can you add that overload? What do you think?
