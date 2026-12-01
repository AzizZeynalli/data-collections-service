# Data Collections

A small Python service for storing collections. Each one has a unique ID, a string value, and links to zero or more other collections. Links have a direction. Cycles are allowed.

## Run the sample

From the project root, with Python 3.9 and the standard library. Use a fresh SQLite file because the sample creates the same users and collections each time.

```sh
sample_dir=$(mktemp -d)
python3 -m data_collections --db "$sample_dir/collections.sqlite" < tests/fixtures/sample.in > "$sample_dir/actual.out"
diff -u tests/fixtures/sample.out "$sample_dir/actual.out"
```

Expected stdout below. A matching run gives no output from `diff`.

```text
user1: "value1"
user2:
user1: ["id2", "id3"]
user2: ["id2", "id3"]
```

The blank after `user2:` is intentional. The admin can see which collections are linked. Reading the value needs a separate permission.

## CLI commands and Python API

One command per line. Successful writes are silent. See [Arguments and quoting](#arguments-and-quoting) for how a line is split into arguments.

Initial requirements are five commands: `UR`, `C`, `R`, `L`, and `E`. I added two more:

- `U` lets experimentalists update a value after creation.
- `V` collects the value of a collection and every collection reachable from it in one call. See [Collecting values with `V`](#collecting-values-with-v).

| Command | Method on `CollectionService` | Behavior |
| --- | --- | --- |
| `UR user roles` | `register_user` | Any caller can register a user. Separate multiple roles with commas (`analyst,admin`) or spaces (`analyst admin`). |
| `C user id "value" [refs...]` | `create_collection` | Experimentalists can supply a nonempty value. Admins can supply links (references). Creating with both a nonempty value and links requires both roles. List references after the value, separated by spaces. |
| `R user id` | `read_value` | Read the stored string. |
| `L user id` | `list_descendants` | List IDs reachable through outgoing links. |
| `E user id [refs...]` | `replace_references` | Replace all outgoing links with the given references, separated by spaces. No targets means clear them. |
| `U user id "value"` *(additional)* | `update_value` | Experimentalists only. Replace the stored string and keep the links. |
| `V user id` *(additional)* | `collect_values` | Analysts and experimentalists. Return the root and every reachable collection as a JSON object of ID to value, sorted by ID. |

### Collecting values with `V`

Analysts and experimentalists often need the data for a collection and all collections reachable from it, not one collection. `V` returns the root and all reachable values in one call. Without it, a client would call `L` to find the descendants and then `R` once per collection.

```text
UR builder admin experimentalist
UR reader analyst
C builder leaf "leaf data"
C builder middle "middle data" leaf
C builder root "root data" middle
E builder leaf root
V reader root
```

Output:

```text
reader: {"leaf": "leaf data", "middle": "middle data", "root": "root data"}
```

Getting the same data with the required commands takes four calls: `R reader root`, `L reader root`, `R reader middle`, and `R reader leaf`. A single `V` call also reads all the values from one database snapshot, so an update between separate `R` calls cannot give a mix of old and new values.

- **Cycles:** `leaf` links back to `root` above. Each collection appears once and the walk always finishes. It uses the same recursive query as `L`, but keeps the root.
- **Permissions:** `V` uses the read permission, so it is allowed for the same roles as `R`.
- **Errors match `R`:** a denied user gets `user:` with blank data, the reason on stderr, and the line does not count as failed. A missing root writes an error to stderr, prints nothing, and makes the batch exit 1. Later lines still run.

### Arguments and quoting

Each line is split like a POSIX shell command, using Python's `shlex`.

- References are separated by spaces. Each argument is one complete collection ID, so an ID can contain a comma. `E admin1 root "a,b" c` links `root` to two collections: `a,b` and `c`.
- Only `UR` splits on commas, so `UR user1 analyst,experimentalist` and `UR user1 analyst experimentalist` are the same.
- Quote any argument that contains spaces, backslashes, or quote characters. Outside quotes, a backslash escapes the next character, so an unquoted `C:\data\run1` is stored as `C:datarun1`.

| Argument as typed | Stored value |
| --- | --- |
| `"field notes"` | `field notes` |
| `"C:\data\run1"` or `'C:\data\run1'` | `C:\data\run1` |
| `"it's done"` | `it's done` |
| `'she said "hi"'` | `she said "hi"` |
| `""` | empty string |

`R` prints the value as JSON, so a stored backslash prints as `\\` and a stored double quote prints as `\"`. For example, `C:\data\run1` prints as `"C:\\data\\run1"`.

## Role decisions

Collections have no owner. Access depends only on global roles. A user with two roles gets the permissions of both. Each column shows what one role grants by itself.

| Action | Analyst | Experimentalist | Admin |
| --- | --- | --- | --- |
| Read a value | Yes | Yes | No |
| Collect the root and reachable values (`V`) | Yes | Yes | No |
| Update a value | No | Yes | No |
| Create with an empty value and no links | No | Yes | Yes |
| Supply a nonempty value on creation | No | Yes | No |
| Supply links on creation | No | No | Yes |
| Replace or clear links | No | No | Yes |
| List descendant IDs | Yes | Yes | Yes |

1. An experimentalist can read a value without the analyst role, so they can check data before and after editing it.
2. An admin acting alone can only create with `""`. An experimentalist fills in the data later with `U`.

The sample has an analyst + experimentalist creating collections. I put that permission on the experimentalist role. Link permissions are separate. Creating with *both* data and links takes experimentalist + admin under these rules. A denied creation should leave no partial collection.

## Assumptions and errors

- Trust the user ID passed to the service. `UR` is a setup command with no acting user.
- Unique user IDs and collection IDs. Creating a collection with a duplicate ID fails.
- Reference targets must exist. If one target in an edit is missing, keep all the old links.
- A denied read (`R` or `V`) prints `user:` with blank data and writes the reason to stderr. I treat this as an expected result, so it does not count as a failed line. An allowed `R` of an empty string prints `user: ""`.
- Denied list: prints nothing on stdout, the reason goes to stderr, and the line counts as failed. Every role can list, so only an unregistered user hits this.
- Missing collection on an authorized read (`R` or `V`): error on stderr, no result on stdout. Continue with the next line.
- A bad command also goes to stderr. Later valid commands still run. Batch exit status is 1 if any line failed.

## Architecture

![CLI calls the service, which checks permission rules and reads or writes SQLite](docs/architecture.jpeg)

- CLI: parse commands, call Python methods, format results.
- `CollectionService`: enforce permissions and run collection operations. Same checks for a Python caller and a CLI caller.
- `permissions.py`: roles allowed for each action.
- SQLite: one local file. Tables for `users`, `user_roles`, `collections`, and `collection_references`. Replacing links happens in one transaction so a bad target cannot leave a half-finished edit.

## How listing works

Example: `a → b → c → a`. Also `x → a`. Listing from `a` gives `["b", "c"]`. The link from `x` points the other way.

The recursive SQLite query starts at the requested ID. Follow outgoing links and keep only IDs in the recursive result. SQL `UNION` drops IDs already seen. When the query reaches `a` again, it has nothing new to add. Same idea when two paths lead to the same collection.

Return each descendant once, sorted by ID. Leave out the starting ID. No descendants gives `[]`.

`collect_values` runs the same recursive query and joins the values in the same SQL statement, so IDs and values come from one snapshot. It keeps the starting ID, so a root with no links gives just `{"root": "root data"}`.

## Testing

```sh
python3 -m unittest discover -s tests -v
```

I used test-driven development for the main workflows. One example was the CLI sample. The test expected four lines and got empty stdout. After wiring the commands to the service, the same test passed.

Other cases I wanted to catch:

- Denied update leaves the original value alone.
- Failed link replacement keeps the old links.
- Listing finishes even with a cycle.
- Persistence across restarts. One CLI process writes users, values, and links. A second process reads them from the same file.
- Unknown command followed by a valid read. The read still prints and the batch exits with an error.
- Collecting values through a cycle with a shared descendant returns each collection once.
- `V` matches `R` for denied access, and a missing root fails the batch while the next command still runs.

Last confirmed run: 34 passing tests, including the experimentalist read rule, the admin empty-value rule, the `U` and `V` commands, comma-containing reference IDs, and quoted backslashes and apostrophes.

## Limits and future work

Current scope: a trusted local caller and a single SQLite file.

- **Remote users:** add authenticated requests, restrict who can assign roles, and restrict access to the database file.
- **HTTP API:** FastAPI could call the same service methods, so permission checks stay in one place.
- **Audit logs:** record each action and its outcome without storing collection values.
- **Large graphs:** listing and collecting values load the full reachable result into memory. Larger workloads would need explicit traversal and result-size limits, with pagination considered for returning results.
- **Concurrent writes:** not tested. SQLite allows one writer at a time, so lock contention may cause commands to fail.
- **Shared storage:** Postgres if several hosts need the same data or concurrent writes become a bottleneck.