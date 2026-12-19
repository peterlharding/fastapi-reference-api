# Server-side pages with no framework

**Choice.** The optional website is Jinja2 and Bootstrap, with its own cookie session and almost no script.

**Why.** Lists are searched, sorted and paged by their address, and forms are plain forms, so pages work with the Back button, bookmarks and a slow connection.
With nothing inline, the strictest Content Security Policy holds.

**Details worth knowing.**

* Its cookie is `SameSite=Lax`, so that a link in an email finds the user signed in; forms are protected by checking where they came from.
* It is kept apart (`app/web`) and marked where it is not, so an app can be made without it.
* An app that needs rich interaction should use the React reference rather than grow scripts here.
