<!-- 227 requests, 45 route x method -->
| route | method | requests | identical | differs | statuses (master/v2) |
|---|---|---|---|---|---|
| `/api/bookmarks/<ns>/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/bookmarks/<ns>/<handle>` | PUT | 1 | 1 | 0 | 200/200×1 |
| `/api/citations/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/citations/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/citations/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/citations/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/events/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/events/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/events/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/families/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/families/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/families/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/families/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/media/` | POST | 3 | 1 | 2 | 201/201×3 |
| `/api/media/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/media/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/media/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 404/404×1 |
| `/api/metadata/researcher/` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/name-groups/<surname>/<group>` | POST | 1 | 1 | 0 | 201/201×1 |
| `/api/notes/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/notes/<handle>` | DELETE | 1 | 1 | 0 | 404/404×1 |
| `/api/notes/<handle>` | PUT | 3 | 3 | 0 | 200/200×2, 412/412×1 |
| `/api/notes/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/objects/` | POST | 3 | 3 | 0 | 201/201×2, 400/400×1 |
| `/api/objects/delete-by-handle/` | POST | 2 | 2 | 0 | 200/200×2 |
| `/api/objects/edit-by-handle/` | POST | 7 | 7 | 0 | 200/200×6, 422/422×1 |
| `/api/people/` | POST | 4 | 4 | 0 | 201/201×4 |
| `/api/people/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/people/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/places/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/places/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/places/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/repositories/` | POST | 4 | 4 | 0 | 201/201×4 |
| `/api/repositories/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/repositories/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/repositories/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/sources/` | POST | 3 | 3 | 0 | 201/201×3 |
| `/api/sources/<handle>` | PUT | 2 | 2 | 0 | 200/200×2 |
| `/api/sources/<phoenix>/merge/<titanic>` | POST | 1 | 1 | 0 | 200/200×1 |
| `/api/tags/` | POST | 1 | 1 | 0 | 201/201×1 |
| `/api/tags/<handle>` | DELETE | 1 | 1 | 0 | 200/200×1 |
| `/api/tags/<handle>` | PUT | 1 | 1 | 0 | 200/200×1 |
| `/api/transactions/` | POST | 1 | 1 | 0 | 400/400×1 |
| `/api/transactions/history/<id>/undo` | GET | 72 | 72 | 0 | 200/200×72 |
| `/api/transactions/history/<id>/undo` | POST | 72 | 70 | 2 | 200/200×72 |

TOTAL 227 identical 223
