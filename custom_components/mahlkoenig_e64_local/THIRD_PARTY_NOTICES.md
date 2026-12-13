# Third-party notices

## ressl/mahlkoenig-e64-ws

`cloud.py` is based on the Mahlkönig Sync cloud client of
<https://github.com/ressl/mahlkoenig-e64-ws> (`sync_api.py`, `const.py`):
endpoint paths, request bodies, field names and the login flow. The code was
rewritten and reduced to read-only access.

`xenia.py` follows the Grind-by-Sync machine emulation of the same project
(`gbs_server.py`): request paths, JSON keys and status codes. The code was
rewritten.

```
MIT License

Copyright (c) 2026 Robert Ressl (https://ressl.ch)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## e64ws-open-firmware (alert names and urgency)

`alerts.py` takes the names and the urgency of the grinder's 36 alert types from
[tylerfeldstein/e64ws-open-firmware](https://github.com/tylerfeldstein/e64ws-open-firmware)
(`programs/control/alert-types.hpp`, commit d5bbc72), released into the public domain
(The Unlicense). The German and English texts are our own wording. No code of that
project is used.
