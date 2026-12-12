<!-- 1403 requests, 86 route x method -->
| route | method | requests | identical | differs | statuses (master/v2) |
|---|---|---|---|---|---|
| `/api/anniversaries.ics` | GET | 3 | 3 | 0 | 422/422×3 |
| `/api/backups/` | GET | 1 | 1 | 0 | 501/501×1 |
| `/api/bookmarks/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/bookmarks/<namespace>` | GET | 9 | 9 | 0 | 200/200×9 |
| `/api/citations/` | GET | 48 | 48 | 0 | 200/200×46, 404/404×2 |
| `/api/citations/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/config/` | GET | 1 | 1 | 0 | 403/403×1 |
| `/api/date-formats/` | GET | 2 | 2 | 0 | 200/200×2 |
| `/api/events/` | GET | 60 | 60 | 0 | 200/200×58, 404/404×2 |
| `/api/events/<h1>/span/<h2>` | GET | 3 | 3 | 0 | 200/200×3 |
| `/api/events/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/exporters/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/exporters/<extension>` | GET | 5 | 5 | 0 | 200/200×5 |
| `/api/facts/` | GET | 4 | 4 | 0 | 200/200×1, 422/422×3 |
| `/api/families/` | GET | 45 | 45 | 0 | 200/200×43, 404/404×2 |
| `/api/families/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/families/<handle>/timeline` | GET | 15 | 15 | 0 | 200/200×15 |
| `/api/filters/` | GET | 2 | 2 | 0 | 200/200×2 |
| `/api/filters/<namespace>` | GET | 9 | 9 | 0 | 200/200×9 |
| `/api/filters/<namespace>/<name>` | GET | 9 | 9 | 0 | 404/404×9 |
| `/api/holidays/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/holidays/<country>/<y>/<m>/<d>` | GET | 2 | 2 | 0 | 404/404×2 |
| `/api/importers/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/importers/<extension>` | GET | 3 | 3 | 0 | 200/200×3 |
| `/api/living/<handle>` | GET | 8 | 8 | 0 | 200/200×8 |
| `/api/living/<handle>/dates` | GET | 8 | 8 | 0 | 200/200×8 |
| `/api/media/` | GET | 56 | 56 | 0 | 200/200×54, 404/404×2 |
| `/api/media/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/metadata/` | GET | 2 | 2 | 0 | 200/200×2 |
| `/api/metadata/researcher/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/metadata/server/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/name-formats/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/name-groups/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/name-groups/<surname>` | GET | 4 | 4 | 0 | 200/200×4 |
| `/api/name-groups/<surname>/<group>` | GET | 4 | 4 | 0 | 404/404×1, 500/500×3 |
| `/api/notes/` | GET | 47 | 47 | 0 | 200/200×45, 404/404×2 |
| `/api/notes/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/oidc/config/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/openapi.json` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/people/` | GET | 91 | 91 | 0 | 200/200×89, 404/404×1, 422/422×1 |
| `/api/people/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/people/<handle>/dna/matches` | GET | 4 | 4 | 0 | 200/200×4 |
| `/api/people/<handle>/timeline` | GET | 24 | 24 | 0 | 200/200×20, 422/422×4 |
| `/api/people/<handle>/ydna` | GET | 4 | 4 | 0 | 200/200×4 |
| `/api/places/` | GET | 45 | 45 | 0 | 200/200×43, 404/404×2 |
| `/api/places/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/places/coordinates/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/register/config/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/relations/<h1>/<h2>` | GET | 12 | 12 | 0 | 200/200×12 |
| `/api/relations/<h1>/<h2>/all` | GET | 6 | 6 | 0 | 200/200×6 |
| `/api/relations/<h1>/<h2>/paths` | GET | 6 | 6 | 0 | 200/200×6 |
| `/api/reports/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/reports/<report_id>` | GET | 4 | 4 | 0 | 200/200×3, 404/404×1 |
| `/api/repositories/` | GET | 40 | 40 | 0 | 200/200×38, 404/404×2 |
| `/api/repositories/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/search/` | GET | 42 | 42 | 0 | 200/200×42 |
| `/api/sources/` | GET | 44 | 44 | 0 | 200/200×42, 404/404×2 |
| `/api/sources/<handle>` | GET | 67 | 67 | 0 | 200/200×60, 404/404×1, 422/422×6 |
| `/api/tags/` | GET | 33 | 33 | 0 | 200/200×31, 404/404×1, 422/422×1 |
| `/api/tags/<handle>` | GET | 1 | 1 | 0 | 404/404×1 |
| `/api/tasks/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/timelines/families/` | GET | 2 | 2 | 0 | 200/200×2 |
| `/api/timelines/people/` | GET | 3 | 3 | 0 | 200/200×3 |
| `/api/transactions/history/` | GET | 6 | 6 | 0 | 200/200×5, 422/422×1 |
| `/api/transactions/history/<id>` | GET | 5 | 5 | 0 | 200/200×4, 404/404×1 |
| `/api/transactions/history/<id>/undo` | GET | 5 | 5 | 0 | 200/200×4, 404/404×1 |
| `/api/transactions/history/objects/<class>/<handle>` | GET | 8 | 8 | 0 | 422/422×8 |
| `/api/transactions/history/users/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/translations/` | GET | 2 | 2 | 0 | 200/200×2 |
| `/api/translations/<language>` | GET | 3 | 3 | 0 | 422/422×3 |
| `/api/trees/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/trees/<tree_id>` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/trees/<tree_id>/config` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/types/` | GET | 2 | 2 | 0 | 200/200×1, 422/422×1 |
| `/api/types/custom/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/types/custom/<datatype>` | GET | 10 | 10 | 0 | 200/200×8, 404/404×2 |
| `/api/types/default/` | GET | 2 | 2 | 0 | 200/200×1, 422/422×1 |
| `/api/types/default/<datatype>` | GET | 10 | 10 | 0 | 200/200×9, 404/404×1 |
| `/api/types/default/<datatype>/map` | GET | 10 | 10 | 0 | 200/200×9, 404/404×1 |
| `/api/users/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/users/-/access-tokens/<scope>/` | GET | 1 | 1 | 0 | 422/422×1 |
| `/api/users/-/access-tokens/<scope>/tokens/` | GET | 1 | 1 | 0 | 422/422×1 |
| `/api/users/-/oidc-accounts/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/users/-/push-subscriptions/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/api/users/<user_name>/` | GET | 1 | 1 | 0 | 200/200×1 |
| `/ready` | GET | 1 | 1 | 0 | 200/200×1 |

TOTAL 1403 identical 1403
