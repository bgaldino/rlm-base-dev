"""Expression Set tooling (standalone, CumulusCI-free; ``sf``-CLI transport).

A full-lifecycle toolkit for BRE Expression Sets (pricing /
discovery / rating / qualification procedures and constraint rules). It covers
the whole lifecycle — inspect, export, trace, diff, and the guarded
create/replace/overlay/activate/delete mutators — on the ``sf`` CLI transport,
so **no access token is ever handled or passed** (``--target-org`` is the *SF
CLI* alias, e.g. ``rlm-base__beta``, never the CCI alias).

Runs without CumulusCI. This package imports **nothing** from ``tasks/``; the
toolkit is its own program over the ``sf`` CLI, which it calls through
``_shared/sf_rest.py``. Two CCI tasks import modules of it, all of them
stdlib-only: ``tasks/rlm_expression_set_connect.py`` the deactivate → mutate →
recover state machine (``_engine``) and the version guards (``_guards``), so the
two surfaces run the same lifecycle code; ``tasks/rlm_deploy_expression_sets.py``
``_guards``, ``_overlay`` and ``_schema``. Everything else is separate. The
Connect tasks validate with ``tasks/expression_set_schema.py``, the original of
which ``_schema.py`` is a copy.

Shared internals live at the package root as ``_*`` modules:

- ``_client``    — the ``sf``-CLI transport (``Transport`` seam + request/SOQL fns)
- ``_resolve``   — api-name → ExpressionSet / ExpressionSetDefinition / version ids
- ``_guards``    — pure version guards (executing version, multi-version import rule)
- ``_schema``    — vendored validator + enums (mirror of the task's copy)
- ``_payload``   — verb-specific field rules + HTML-entity normalization (pure)
- ``_overlay``   — declarative step/variable merge (pure)
- ``_graph``     — producer/consumer dependency graph + 3-scope classifier (pure)
- ``_engine``    — the shared deactivate → mutate → recover state machine (``LifecycleCore``)
- ``_lifecycle`` — the toolkit's adapter over it (``LifecycleEngine``, ``Transport`` seam)

The commands are the scripts beside this package. They import it as ``from
expression_sets._x import ...``, as the tasks do after they put the skill's
``scripts/`` folder on ``sys.path``. No command is wired into ``cumulusci.yml`` or
any flow.
"""
