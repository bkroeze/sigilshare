# Sigilshare Migration to artful.one

This app installs into a host Django project as the `sigils` app. The package name is `sigilshare`, but the Django app label and default database table prefix are `sigils`.

## Recommended Sequence

1. Back up both SQLite databases.
2. Export data-only SQL for the Sigilshare tables from the source database.
3. Install this package into `artful.one` from the git repository.
4. Add `sigils` to `INSTALLED_APPS`.
5. Include `sigils.urls` in the host URL configuration, preferably under a path such as `sigils/`.
6. Run migrations in `artful.one`.
7. Import the exported data SQL into the `artful.one` database.
8. Copy uploaded media from the source `MEDIA_ROOT/sigils/` to the target `MEDIA_ROOT/sigils/`.
9. Run `collectstatic` if the deployment serves collected static files.

## Tables to Export

Export data only, not table definitions, for these tables:

- `sigils_activation`
- `sigils_groupinvitation`
- `sigils_groupinvitation_approved_by`
- `sigils_groupmembership`
- `sigils_sigilgroup`
- `sigils_sigilnote`
- `sigils_sigilshare`
- `sigils_targetgroup`
- `sigils_sigil`
- `sigils_userpreference`

The exported rows reference the existing Django user table. Import will work cleanly only if the same user IDs already exist in the target `artful.one` database.

## Notes

`Sigil.target_group` is a foreign key to `sigils_targetgroup`; import Target Group rows before Sigil rows when the import tool enforces foreign keys.

The `Sigil.image` field stores relative file paths such as `sigils/YYYY/MM/...`; the database import does not move those files. Copy the source media files separately after importing the rows.

Templates, CSS, and bundled font assets are package data under the `sigils` app, so host deployments should only need to run `collectstatic` after installation.

If importing with SQLite foreign key checks enabled, import after migrations have created the `sigils_*` tables and after the required users exist.
