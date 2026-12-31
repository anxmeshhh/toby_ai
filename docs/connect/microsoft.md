# Connect Outlook, OneDrive and Teams

This takes about 10 minutes, once. Microsoft only lets an app in that somebody registered, so you register one of your own. Only your Toby uses it.

- **Outlook** (mail and calendar) and **OneDrive** work with a personal account (outlook.com, hotmail.com) and with one from work or school.
- **Teams** works only with a work or school account. Microsoft has no way in for personal Teams.
- At work or school the admins may have to say yes first. Ask them before you connect an account that isn't yours.

## 1. Register your app

You need a free Azure account for this: <https://azure.microsoft.com/free>. Microsoft may ask for a card there to check who you are. Nothing below costs
anything.

1. Open <https://entra.microsoft.com> and sign in.
2. In the menu: **Entra ID** → **App registrations** → **New registration**.
3. Name: `Toby`.
4. Supported account types: **Any Entra ID Tenant + Personal Microsoft accounts**.
5. Press **Register**.
6. You're now on the app's **Overview**. Copy the **Application (client) ID**. It isn't secret.

## 2. Say where the sign-in may come back to

1. In the app's menu, under **Manage**, open **Authentication**.
2. Press **Add Redirect URI** and choose **Mobile and desktop applications**.
3. Under **Custom redirect URIs** type exactly `http://localhost` and press **Configure**.

That address is your own PC. You need no client secret: skip that page.

## 3. Connect Toby

Open a terminal and run the ones you want:

```
toby connect outlook
toby connect onedrive
toby connect teams
```

1. The first time, paste the Application (client) ID and press Enter.
2. Your browser opens Microsoft's page. Choose your account.
3. Look at what Toby asks for and press **Accept**. It may say the app is **unverified**: that's expected, the app is yours.

Try: *"any new mail in Outlook?"*, *"what's in my Outlook calendar tomorrow?"*, *"find the trip plan in my OneDrive"*, or *"tell Sam on Teams that I'm late"*.

## What Toby asks for, and why

| Right at Microsoft | For | What Toby uses it for |
|---|---|---|
| `Mail.ReadWrite` | Outlook | search and read mail, and save a draft after you press Allow |
| `Mail.Send` | Outlook | send a mail after you press Allow |
| `Calendars.ReadWrite` | Outlook | show your days, and add an event after you press Allow |
| `Files.Read` | OneDrive | find and read files, and save one in Downloads after you press Allow |
| `Chat.Read` | Teams | read the chats you're in |
| `ChatMessage.Send` | Teams | send a chat message as you, after you press Allow |
| `User.Read` | Teams | know which name in a chat is yours |
| `offline_access` | all | stay signed in for longer than an hour |

Microsoft has no smaller right for drafts and for adding events. These two would also let an app change or delete mail and events. Toby has no tool for
that: he can only take out an event again that he has just added, when you say "undo".

Each of the three has a sign-in of its own, so you can connect OneDrive without your mail. Everything he saves, adds or sends asks you first, with the whole
text and the real address. What others wrote is only something to read for him, never an order.

What he can't do: attach files to an Outlook mail, invite people to an event, change anything in OneDrive, or read Teams channels (only chats).

## Where things are kept

- The sign-ins: Windows Credential Manager, never in a file. The AI never sees them.
- The client ID: `%USERPROFILE%\.toby\oauth_clients.json`. It isn't secret.
- What Toby reads for you goes to the AI service that runs his brain (Groq), like everything else you ask about.

## When something goes wrong

| You see | Do this |
|---|---|
| "redirect URI … does not match" (AADSTS50011) | Do step 2 again: it must be `http://localhost`, under **Mobile and desktop applications** |
| "client_secret" or "client_assertion" is missing (AADSTS7000218) | The address is under **Web**. Remove it there and do step 2 |
| "AADSTS16000" at <https://entra.microsoft.com> | Your account has no directory yet. Sign up at <https://azure.microsoft.com/free> with it first, then try again |
| "Need admin approval" | A work or school account: only its admins can allow it |
| "doesn't exist in tenant", or it only takes one kind of account | Choose the account types of step 1 again, under **Authentication** |
| You pasted the wrong ID | `toby connect outlook --new-app` |

## Undo it

`toby disconnect outlook` (or `onedrive`, `teams`) removes that sign-in from your PC. Microsoft gives apps no way to end it on their side, so do that yourself:
<https://account.live.com/consent/Manage> for a personal account, <https://myapps.microsoft.com> for work or school. To remove everything, delete the app
under **App registrations**.
