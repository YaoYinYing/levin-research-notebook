# Recording and file governance implementation plan

The report renderer acts after work. Reliable recording needs a task identity before execution, and file governance needs that identity to reach every writer. The plugin now supplies the allocation and observation side of this contract. The installed Creator SDK exposes tools and background jobs, but no public conversation-start or generic tool-interception registration.

## Delivered in 0.26.0

Project opt-in installs a managed block in `AGENTS.md`. Task begin binds task and session IDs to an existing Notebook experiment and allocates output directories. Retrying begin preserves the experiment and baseline. Declared output checks reject parent traversal, paths outside task allocations and local symlink components. Bounded metadata inventories and persisted audits identify changes and unregistered files. The same collector runs with standard-library Python on a remote host and its snapshots can be submitted for comparison. Tool schemas, agent calls and limits live in the [governance reference](../skills/levin-research-notebook-runtime/references/governance.md).

Project instructions depend on Levin loading and following `AGENTS.md`. This release reports `host_hooks=false` and `write_enforcement=false`. Remote snapshot ingestion reports unverified caller provenance. Successful path checking means the declared paths passed, with local and remote verification scopes stated in the response.

## Host work required for automatic activation

Levin should call task begin before the first scientific execution or file mutation, with its conversation ID, stable task ID and acting agent ID. Continuation, model change and agent handoff must reuse the binding. The host should load project opt-in before offering the first mutation tool. Startup must expose failure to establish the binding so execution cannot silently proceed as recorded.

Before dispatching filesystem, shell, Python, plugin, SSH or scheduler operations, the host must propagate allocation roots and check declared destinations. It must distinguish the plugin's own metadata writes from user job writes to avoid recursive recording. Commands need their actual cwd, environment, code revision, start time, execution ID and terminal outcome recorded through the existing run API. Interrupted operations retain pending state until reconciled. A retry gets its own execution identity linked to the original attempt.

Filesystem enforcement requires OS-level write restrictions or an execution worker restricted to permitted roots. Checking shell text or cwd alone cannot constrain arbitrary code. The local and SSH workers must independently resolve symlinks on the machine doing the write. Remote jobs need the same task binding and allocated roots, including scheduler jobs and descendants. After execution the host forwards actual created/modified outputs, return status and audit coverage. These machine facts support later authored observations and reports.

## Acceptance and remaining validation

Plugin tests exercise project opt-in without losing existing instructions, task replay and takeover, independent concurrent task allocations, lexical and symlink rejection, unregistered file detection, incomplete inventory handling, persisted receipts and reported remote deltas. Package checks verify the public tool schemas and portable collector ship together.

Native host acceptance requires a new research conversation to record its first command without a reminder, continuation to reuse the experiment, and both local and SSH attempts outside allowed roots to be rejected by the execution layer. A permission-denied directory or interrupted scan must produce incomplete coverage. Remote disconnection and background job completion must remain reconcilable. These require a host implementation and a reachable test SSH environment.

Existing project cleanup begins with a read-only inventory and reference review. A snapshot cannot establish ownership of all old files. Actual migration and deletion remain separately reviewable operations with source/destination lists and rollback information.
