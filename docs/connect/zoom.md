# Connect Zoom

This takes about 8 minutes, once. Zoom only lets an app in that somebody registered, so you make one of your own. Only your Toby uses it, and it never gets
published. A free Zoom account is enough. At work or school the admins may have to allow you to make apps: ask them first.

## 1. Make the app

1. Open <https://marketplace.zoom.us> and sign in with your Zoom account.
2. Press **Develop** → **Build an app**, choose **General app** and press **Create**. (No **Develop**, only **Developers** in a corner? It's the same.)
3. Press the pencil next to the name and call it `Toby`.
4. **Select how the app is managed**: choose **User-managed**. Then it only sees your own account.

## 2. The ID and the way back

Still on **Basic Information**:

1. Under **App Credentials**, turn on **Use Public Client OAuth**.
2. As redirect URL of that public client, type exactly `http://127.0.0.1/` (with the slash at the end). Add the same line to the **OAuth allow list**.
   That address is your own PC.
3. Copy the **public client ID**. It's another one than the Client ID above it. You need no client secret.

If Zoom also wants an OAuth redirect URL for the other, normal client, any https address will do, like `https://example.com`. Toby doesn't use it.

## 3. What it may do

1. Open **Scopes** and press **Add Scopes**.
2. Search for these three and tick them (not the ones that end in `:admin`):

| Right in Zoom | What Toby uses it for |
|---|---|
| `meeting:read:list_meetings` | show your meetings and their links |
| `meeting:read:list_upcoming_meetings` | also the ones you're invited to, for the next 24 hours |
| `meeting:write:meeting` | make a meeting after you press Allow. Leave it out if he should only look |

3. If it asks what they're for, write `My own assistant on my own PC`.

You don't have to submit or publish the app.

## 4. Connect Toby

Open a terminal and run:

```
toby connect zoom
```

Paste the public client ID and press Enter. Your browser opens Zoom's page: press **Allow**.

Try: *"what's my next Zoom meeting?"*, *"open its link"*, or *"make a Zoom meeting about the trip tomorrow at 3"*.

A new meeting asks you first, with its name, day and time. He gives you the link and invites nobody. He can't change or delete a meeting, or see recordings.
Zoom also sends a secret link that starts a meeting as you: he never shows that one, not even to the AI.

## Where things are kept

- The sign-in: Windows Credential Manager, never in a file. The AI never sees it.
- The client ID: `%USERPROFILE%\.toby\oauth_clients.json`. It isn't secret.
- What Toby reads for you goes to the AI service that runs his brain (Groq), like everything else you ask about.

## When something goes wrong

| You see | Do this |
|---|---|
| "Invalid redirect" (4700) | Do step 2 again: the public client needs exactly `http://127.0.0.1/` |
| "Invalid client_id" | You copied the normal Client ID. Run `toby connect zoom --new-app` and paste the **public** one |
| "does not contain scopes" | Do step 3, then `toby connect zoom` again |
| "Zoom ended the zoom sign-in" | Zoom does this after 90 days without Toby. Run `toby connect zoom` again |

## Undo it

`toby disconnect zoom` removes the sign-in from your PC and ends it at Zoom too. To remove everything, delete the app on the Marketplace.
