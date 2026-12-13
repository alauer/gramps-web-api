<!-- 228 route x method registered (identical set on master and combined-v2); 174 exercised; 0 log rows unmatched -->
| route | method | result | requests | identical | statuses (master/v2) | run / reason |
|---|---|---|---|---|---|---|
| `/` | GET | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/` | POST | not run | 0 | 0 | | frontend SPA catch-all; POST is not a real endpoint (405 path) |
| `/<path:path>` | GET | not run | 0 | 0 | | frontend SPA catch-all (static index.html); GET / covered, identical |
| `/<path:path>` | POST | not run | 0 | 0 | | frontend SPA catch-all (static index.html); GET / covered, identical |
| `/api/anniversaries.ics` | GET | identical | 3 | 3 | 422/422×3 | GET sweep |
| `/api/backups/` | GET | identical | 1 | 1 | 501/501×1 | GET sweep |
| `/api/backups/` | POST | not run | 0 | 0 | | backups: 501 on both (not configured) |
| `/api/backups/<string:backup_id>` | DELETE | not run | 0 | 0 | | backups: 501 on both (not configured) |
| `/api/backups/<string:backup_id>` | GET | not run | 0 | 0 | | backups: 501 on both (not configured) |
| `/api/backups/<string:backup_id>/restore` | POST | not run | 0 | 0 | | backups: 501 on both (not configured) |
| `/api/backups/restore` | POST | not run | 0 | 0 | | backups: 501 on both (not configured) |
| `/api/bookmarks/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/bookmarks/<string:namespace>` | GET | identical | 9 | 9 | 200/200×9 | GET sweep |
| `/api/bookmarks/<string:namespace>/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/bookmarks/<string:namespace>/<string:handle>` | PUT | identical | 1 | 1 | 200/200×1 | writes |
| `/api/chat/` | POST | not run | 0 | 0 | | AI chat: no LLM configured in the lab |
| `/api/citations/` | GET | identical | 48 | 48 | 200/200×46, 404/404×2 | GET sweep |
| `/api/citations/` | POST | identical | 3 | 3 | 201/201×3 | writes |
| `/api/citations/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/citations/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/citations/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/citations/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/citations/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/config/` | GET | identical | 1 | 1 | 403/403×1 | GET sweep |
| `/api/config/<string:key>/` | DELETE | not run | 0 | 0 | | server config admin (users DB) |
| `/api/config/<string:key>/` | GET | not run | 0 | 0 | | server config admin (users DB) |
| `/api/config/<string:key>/` | PUT | not run | 0 | 0 | | server config admin (users DB) |
| `/api/date-formats/` | GET | identical | 2 | 2 | 200/200×2 | GET sweep |
| `/api/events/` | GET | identical | 60 | 60 | 200/200×58, 404/404×2 | GET sweep |
| `/api/events/` | POST | identical | 4 | 4 | 201/201×4 | query/filters/rest, writes |
| `/api/events/<string:handle1>/span/<string:handle2>` | GET | identical | 3 | 3 | 200/200×3 | GET sweep |
| `/api/events/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/events/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/events/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/events/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/events/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/exporters/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/exporters/<string:extension>` | GET | identical | 5 | 5 | 200/200×5 | GET sweep |
| `/api/exporters/<string:extension>/file` | GET | identical | 11 | 11 | 200/200×11 | exports |
| `/api/exporters/<string:extension>/file` | POST | identical | 1 | 1 | 201/201×1 | query/filters/rest |
| `/api/exporters/<string:extension>/file/processed/<string:filename>` | GET | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/facts/` | GET | identical | 4 | 4 | 200/200×1, 422/422×3 | GET sweep |
| `/api/families/` | GET | identical | 45 | 45 | 200/200×43, 404/404×2 | GET sweep |
| `/api/families/` | POST | identical | 3 | 3 | 201/201×3 | writes |
| `/api/families/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/families/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/families/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/families/<string:handle>/timeline` | GET | identical | 15 | 15 | 200/200×15 | GET sweep |
| `/api/families/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/families/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/filters/` | GET | identical | 2 | 2 | 200/200×2 | GET sweep |
| `/api/filters/<string:namespace>` | GET | identical | 9 | 9 | 200/200×9 | GET sweep |
| `/api/filters/<string:namespace>` | POST | identical | 1 | 1 | 201/201×1 | query/filters/rest |
| `/api/filters/<string:namespace>` | PUT | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/filters/<string:namespace>/<string:name>` | DELETE | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/filters/<string:namespace>/<string:name>` | GET | identical | 9 | 9 | 404/404×9 | GET sweep |
| `/api/holidays/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/holidays/<string:country>/<int:year>/<int:month>/<int:day>` | GET | identical | 2 | 2 | 404/404×2 | GET sweep |
| `/api/importers/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/importers/<string:extension>` | GET | identical | 3 | 3 | 200/200×3 | GET sweep |
| `/api/importers/<string:extension>/file` | POST | differs | 2 | 0 | 201/201×2 | import/delete-all — the importer mints random handles (Gramps importxml/GEDCOM, replace_import_handle on a non-empty tree); every table is identical with handles masked, row counts equal |
| `/api/importers/<string:extension>/file/restore` | POST | not run | 0 | 0 | | importer upload covered via POST /importers/<ext>/file |
| `/api/living/<string:handle>` | GET | identical | 8 | 8 | 200/200×8 | GET sweep |
| `/api/living/<string:handle>/dates` | GET | identical | 8 | 8 | 200/200×8 | GET sweep |
| `/api/media/` | GET | identical | 56 | 56 | 200/200×54, 404/404×2 | GET sweep |
| `/api/media/` | POST | differs | 3 | 1 | 201/201×3 | writes — harness: JSON POSTed to the file-upload endpoint, so each server minted a random handle (2 of 3) |
| `/api/media/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/media/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/media/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/media/<string:handle>/cropped/<int:x1>/<int:y1>/<int:x2>/<int:y2>` | GET | identical | 7 | 7 | 200/200×7 | media files |
| `/api/media/<string:handle>/cropped/<int:x1>/<int:y1>/<int:x2>/<int:y2>/thumbnail/<int:size>` | GET | identical | 7 | 7 | 200/200×7 | media files |
| `/api/media/<string:handle>/face_detection` | GET | identical | 7 | 7 | 200/200×7 | media files |
| `/api/media/<string:handle>/file` | GET | identical | 17 | 17 | 200/200×17 | media files, query/filters/rest |
| `/api/media/<string:handle>/file` | PUT | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/media/<string:handle>/ocr` | POST | identical | 1 | 1 | 201/201×1 | tree admin/misc |
| `/api/media/<string:handle>/thumbnail/<int:size>` | GET | identical | 16 | 16 | 200/200×16 | media files |
| `/api/media/<string:handle>/tile/<int:z>/<int:x>/<int:y>` | GET | identical | 14 | 14 | 404/404×14 | media files |
| `/api/media/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 404/404×1 | writes |
| `/api/media/archive/` | POST | identical | 1 | 1 | 200/200×1 | media files |
| `/api/media/archive/<string:filename>` | GET | identical | 1 | 1 | 200/200×1 | media files |
| `/api/media/archive/upload/zip` | POST | not run | 0 | 0 | | ZIP media upload: writes files only |
| `/api/media/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/metadata/` | GET | identical | 2 | 2 | 200/200×2 | GET sweep |
| `/api/metadata/researcher/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/metadata/researcher/` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/metadata/server/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/name-formats/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/name-groups/` | GET | identical | 3 | 3 | 200/200×2, 404/404×1 | GET sweep |
| `/api/name-groups/` | POST | identical | 1 | 1 | 400/400×1 | query/filters/rest |
| `/api/name-groups/<string:surname>` | GET | identical | 3 | 3 | 200/200×3 | GET sweep |
| `/api/name-groups/<string:surname>` | POST | identical | 1 | 1 | 400/400×1 | query/filters/rest |
| `/api/name-groups/<string:surname>/<string:group>` | GET | identical | 3 | 3 | 500/500×3 | GET sweep |
| `/api/name-groups/<string:surname>/<string:group>` | POST | identical | 1 | 1 | 201/201×1 | writes |
| `/api/notes/` | GET | identical | 47 | 47 | 200/200×45, 404/404×2 | GET sweep |
| `/api/notes/` | POST | identical | 3 | 3 | 201/201×3 | writes |
| `/api/notes/<string:handle>` | DELETE | identical | 1 | 1 | 404/404×1 | writes |
| `/api/notes/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/notes/<string:handle>` | PUT | identical | 3 | 3 | 200/200×2, 412/412×1 | writes |
| `/api/notes/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/notes/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/objects/` | POST | identical | 4 | 4 | 201/201×3, 400/400×1 | query/filters/rest, writes |
| `/api/objects/delete-by-handle/` | POST | identical | 2 | 2 | 200/200×2 | writes |
| `/api/objects/delete/` | POST | differs | 1 | 0 | 200/200×1 | import/delete-all — ran after the imports: only the default-person handle (random, from the import) differs; repository table identical |
| `/api/objects/edit-by-handle/` | POST | identical | 7 | 7 | 200/200×6, 422/422×1 | writes |
| `/api/oidc/callback/` | GET | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/callback/<string:provider_id>` | GET | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/config/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/oidc/link/` | POST | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/link/complete/` | POST | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/login/` | GET | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/logout/` | GET | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/oidc/tokens/` | POST | not run | 0 | 0 | | OIDC: not configured in the lab |
| `/api/openapi.json` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/parsers/dna-match` | POST | identical | 1 | 1 | 200/200×1 | tree admin/misc |
| `/api/people/` | GET | identical | 92 | 92 | 200/200×90, 404/404×1, 422/422×1 | GET sweep, query/filters/rest |
| `/api/people/` | POST | identical | 5 | 5 | 201/201×5 | query/filters/rest, writes |
| `/api/people/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/people/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/people/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/people/<string:handle>/dna/matches` | GET | identical | 4 | 4 | 200/200×4 | GET sweep |
| `/api/people/<string:handle>/timeline` | GET | identical | 24 | 24 | 200/200×20, 422/422×4 | GET sweep |
| `/api/people/<string:handle>/ydna` | GET | identical | 4 | 4 | 200/200×4 | GET sweep |
| `/api/people/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/people/query/` | POST | identical | 6 | 6 | 200/200×5, 422/422×1 | query/filters/rest |
| `/api/places/` | GET | identical | 45 | 45 | 200/200×43, 404/404×2 | GET sweep |
| `/api/places/` | POST | identical | 4 | 4 | 201/201×4 | query/filters/rest, writes |
| `/api/places/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/places/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/places/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/places/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/places/coordinates/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/places/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/register/config/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/relations/<string:handle1>/<string:handle2>` | GET | identical | 12 | 12 | 200/200×12 | GET sweep |
| `/api/relations/<string:handle1>/<string:handle2>/all` | GET | identical | 6 | 6 | 200/200×6 | GET sweep |
| `/api/relations/<string:handle1>/<string:handle2>/paths` | GET | identical | 6 | 6 | 200/200×6 | GET sweep |
| `/api/reports/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/reports/<string:report_id>` | GET | identical | 4 | 4 | 200/200×3, 404/404×1 | GET sweep |
| `/api/reports/<string:report_id>/file` | GET | differs | 32 | 26 | 200/200×24, 422/422×8 | reports, tree admin/misc — out-t (first run): html reports link CSS from a per-render uuid4 directory; out-t2 with it masked: all identical except 'records txt', whose body matched but master's earlier tree-repair request finished during that step and wrote its 'Check Integrity' undo txn |
| `/api/reports/<string:report_id>/file` | POST | differs | 2 | 1 | 201/201×1, 422/422×1 | reports, tree admin/misc — file_name/url carry a uuid4 per render; the processed file fetched from it is identical |
| `/api/reports/<string:report_id>/file/processed/<string:filename>` | GET | identical | 1 | 1 | 200/200×1 | reports |
| `/api/repositories/` | GET | identical | 40 | 40 | 200/200×38, 404/404×2 | GET sweep |
| `/api/repositories/` | POST | identical | 4 | 4 | 201/201×4 | writes |
| `/api/repositories/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/repositories/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/repositories/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/repositories/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/repositories/query/` | POST | identical | 3 | 3 | 200/200×3 | query/filters/rest |
| `/api/search/` | GET | identical | 42 | 42 | 200/200×42 | GET sweep |
| `/api/search/index/` | POST | not run | 0 | 0 | | search reindex: run by regreset.sh on both sides (index-full) |
| `/api/sources/` | GET | identical | 44 | 44 | 200/200×42, 404/404×2 | GET sweep |
| `/api/sources/` | POST | identical | 4 | 4 | 201/201×4 | query/filters/rest, writes |
| `/api/sources/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/sources/<string:handle>` | GET | identical | 67 | 67 | 200/200×60, 404/404×1, 422/422×6 | GET sweep |
| `/api/sources/<string:handle>` | PUT | identical | 2 | 2 | 200/200×2 | writes |
| `/api/sources/<string:phoenix_handle>/merge/<string:titanic_handle>` | POST | identical | 1 | 1 | 200/200×1 | writes |
| `/api/sources/query/` | POST | identical | 4 | 4 | 200/200×4 | query/filters/rest |
| `/api/swagger-ui` | GET | identical | 1 | 1 | 200/200×1 | query/filters/rest |
| `/api/tags/` | GET | identical | 33 | 33 | 200/200×31, 404/404×1, 422/422×1 | GET sweep |
| `/api/tags/` | POST | identical | 1 | 1 | 201/201×1 | writes |
| `/api/tags/<string:handle>` | DELETE | identical | 1 | 1 | 200/200×1 | writes |
| `/api/tags/<string:handle>` | GET | identical | 1 | 1 | 404/404×1 | GET sweep |
| `/api/tags/<string:handle>` | PUT | identical | 1 | 1 | 200/200×1 | writes |
| `/api/tags/query/` | POST | identical | 3 | 3 | 200/200×3 | query/filters/rest |
| `/api/tasks/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/tasks/<string:task_id>` | GET | not run | 0 | 0 | | Celery task status: no celery in the reg pair (tasks run in-request) |
| `/api/timelines/families/` | GET | identical | 2 | 2 | 200/200×2 | GET sweep |
| `/api/timelines/people/` | GET | identical | 3 | 3 | 200/200×3 | GET sweep |
| `/api/token/` | POST | not run | 0 | 0 | | auth: login used by every harness run (labtok) on both sides; body has random JWTs |
| `/api/token/create_owner/` | GET | not run | 0 | 0 | | auth: login used by every harness run (labtok) on both sides; body has random JWTs |
| `/api/token/create_owner/` | POST | not run | 0 | 0 | | auth: login used by every harness run (labtok) on both sides; body has random JWTs |
| `/api/token/refresh/` | POST | not run | 0 | 0 | | auth: login used by every harness run (labtok) on both sides; body has random JWTs |
| `/api/token/sync/` | POST | not run | 0 | 0 | | auth: login used by every harness run (labtok) on both sides; body has random JWTs |
| `/api/transactions/` | POST | identical | 1 | 1 | 400/400×1 | writes |
| `/api/transactions/history/` | GET | identical | 6 | 6 | 200/200×5, 422/422×1 | GET sweep |
| `/api/transactions/history/<int:transaction_id>` | GET | identical | 5 | 5 | 200/200×4, 404/404×1 | GET sweep |
| `/api/transactions/history/<int:transaction_id>/undo` | GET | differs | 90 | 87 | 200/200×89, 404/404×1 | GET sweep, import/delete-all, query/filters/rest, writes — undo-check of the delete-all after the imports: conflict lists name the import's random handles |
| `/api/transactions/history/<int:transaction_id>/undo` | POST | differs | 85 | 80 | 200/200×85 | import/delete-all, query/filters/rest, writes — same random media handles echoed by the undo of those 2 uploads; plus 1 undo after the imports (the GEDCOM importer mints random handles) |
| `/api/transactions/history/objects/<string:obj_class>/<string:obj_handle>` | GET | identical | 8 | 8 | 422/422×8 | GET sweep |
| `/api/transactions/history/users/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/translations/` | GET | identical | 2 | 2 | 200/200×2 | GET sweep |
| `/api/translations/<string:language>` | GET | identical | 3 | 3 | 422/422×3 | GET sweep |
| `/api/translations/<string:language>` | POST | identical | 1 | 1 | 200/200×1 | tree admin/misc |
| `/api/trees/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/trees/` | POST | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/trees/<string:tree_id>` | PUT | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>/config` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/trees/<string:tree_id>/config` | PUT | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>/disable` | POST | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>/enable` | POST | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>/migrate` | POST | identical | 1 | 1 | 201/201×1 | tree admin/misc |
| `/api/trees/<string:tree_id>/repair` | POST | not run | 0 | 0 | | tree admin: single-tree deployment. NOTE for /repair (card t_e8f40338, reg/regrepair*.py): run alone per side, both 201 {num_errors:0} (master 2070 s, v2 1919 s), each wrote one empty 'Check Integrity' txn, all tables A==B; the earlier asymmetry was the harness (v2 was never called after A timed out). Killed mid-run (ABRT/KILL): nothing written |
| `/api/trees/<string:tree_id>/verify` | POST | identical | 1 | 1 | 201/201×1 | tree admin/misc |
| `/api/types/` | GET | identical | 2 | 2 | 200/200×1, 422/422×1 | GET sweep |
| `/api/types/custom/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/types/custom/<string:datatype>` | GET | identical | 10 | 10 | 200/200×8, 404/404×2 | GET sweep |
| `/api/types/default/` | GET | identical | 2 | 2 | 200/200×1, 422/422×1 | GET sweep |
| `/api/types/default/<string:datatype>` | GET | identical | 10 | 10 | 200/200×9, 404/404×1 | GET sweep |
| `/api/types/default/<string:datatype>/map` | GET | identical | 10 | 10 | 200/200×9, 404/404×1 | GET sweep |
| `/api/users/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/users/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/access-tokens/<string:scope>/` | DELETE | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/access-tokens/<string:scope>/` | GET | identical | 1 | 1 | 422/422×1 | GET sweep |
| `/api/users/-/access-tokens/<string:scope>/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/access-tokens/<string:scope>/tokens/` | GET | identical | 1 | 1 | 422/422×1 | GET sweep |
| `/api/users/-/access-tokens/<string:scope>/tokens/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/access-tokens/<string:scope>/tokens/<int:token_id>/` | DELETE | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/email/confirm/` | GET | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/oidc-accounts/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/users/-/oidc-accounts/<int:account_id>/` | DELETE | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/password/reset/` | GET | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/password/reset/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/push-subscriptions/` | DELETE | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/-/push-subscriptions/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/users/-/push-subscriptions/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/` | DELETE | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/api/users/<string:user_name>/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/` | PUT | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/create_owner/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/merge/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/password/change` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/password/reset/trigger/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/register/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/api/users/<string:user_name>/welcome/` | POST | not run | 0 | 0 | | user admin (users DB, not the tree): untouched by combined-v2 (no users-DB file in the diff) |
| `/ready` | GET | identical | 1 | 1 | 200/200×1 | GET sweep |
| `/static/<path:filename>` | GET | identical | 1 | 1 | 404/404×1 | query/filters/rest |

Totals: differs 7, identical 167, not run 54
Requests compared: 1841, identical 1821
