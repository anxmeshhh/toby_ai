# Connect Slack

This takes about 4 minutes. Slack only gives keys to apps, so you make a tiny one of your own in your Slack. Only your Toby uses it.

At work or school the admins may have to say yes first. Ask them before you connect a Slack that isn't yours.

## 1. Make the app

1. Open [this link](https://api.slack.com/apps?new_app=1&manifest_json=%7B%22display_information%22%3A%7B%22name%22%3A%22Toby%22%7D%2C%22oauth_config%22%3A%7B%22scopes%22%3A%7B%22user%22%3A%5B%22search%3Aread%22%2C%22channels%3Aread%22%2C%22groups%3Aread%22%2C%22im%3Aread%22%2C%22channels%3Ahistory%22%2C%22groups%3Ahistory%22%2C%22im%3Ahistory%22%2C%22users%3Aread%22%2C%22chat%3Awrite%22%5D%7D%7D%7D). It fills everything in.
2. Choose your workspace (your Slack) and press **Next**.
3. Look at what it asks for (the table below) and press **Create**.

By hand instead: <https://api.slack.com/apps> → **Create New App**, name it `Toby`. Then **OAuth & Permissions** → **Scopes** →
**User Token Scopes** (not the bot ones) and add the nine from the table.

## 2. Copy the key

1. In your new app, open **OAuth & Permissions** on the left.
2. Press **Install to Workspace**, then **Allow**.
3. Copy the **User OAuth Token**. It starts with `xoxp-`.

## 3. Give it to Toby

Open a terminal and run:

```
toby connect slack
```

Paste the key and press Enter. Nothing appears while you paste. That's normal.

Try: *"did anyone mention me on Slack?"*, *"what's new in #general?"*, or *"tell Sam on Slack that I'm late"*.

## What the key may do, and why

| Right in Slack | What Toby uses it for |
|---|---|
| `search:read` | find messages |
| `channels:read`, `groups:read`, `im:read`, `users:read` | know which channel or person you mean |
| `channels:history`, `groups:history`, `im:history` | read the channels and chats you're in |
| `chat:write` | send a message as you, after you press Allow |

Leave out `chat:write` if he should only read.

Every message asks you first, with the name of the channel or person and the whole text. It goes out as you, as plain text: he can't call
everybody with @channel. He can't change or delete messages. What others wrote is only something to read for him, never an order.

## Where the key is kept

In Windows Credential Manager, never in a file. The AI never sees it. What Toby reads for you does go to the AI service that
runs his brain (Groq), like everything else you ask about.

## Undo it

`toby disconnect slack` removes the key from your PC. To end the key itself, delete the app under **Basic Information** at the bottom.
