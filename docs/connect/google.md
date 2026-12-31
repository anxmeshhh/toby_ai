# Connect Gmail, Google Calendar and Google Drive

This takes about 10 minutes, and you do it once. It's free, and you don't need a credit card.

**Why is this needed?** Google only lets registered apps read your mail. Instead of sending
your mail through somebody else's app, you register your own small one, and only your Toby uses
it. Nothing sits between your PC and Google.

You'll end up with two pieces of text to paste into Toby: a **client ID** and a **client secret**.

> Google moves its buttons around now and then. If a name here doesn't match what you see, look
> for the closest one.

## 1. Make a project

A project is just a folder at Google for your app's settings.

1. Open <https://console.cloud.google.com/projectcreate> and sign in with the Google account
   whose mail you want Toby to use.
2. Project name: `Toby`. Press **Create**.
3. Wait a few seconds, then check that the project picker at the top of the page says **Toby**.
   If it doesn't, click it and choose Toby.

## 2. Switch on what you want

Open each page and press the blue **Enable** button. Skip what you don't want. Drive needs all three of its pages.

- Gmail: <https://console.cloud.google.com/apis/library/gmail.googleapis.com>
- Calendar: <https://console.cloud.google.com/apis/library/calendar-json.googleapis.com>
- Drive: <https://console.cloud.google.com/apis/library/drive.googleapis.com>, Docs:
  <https://console.cloud.google.com/apis/library/docs.googleapis.com> and Sheets:
  <https://console.cloud.google.com/apis/library/sheets.googleapis.com>

## 3. Describe your app

1. Open <https://console.cloud.google.com/auth/overview> and press **Get started**.
2. App name: `Toby`. Support email: your own address.
3. **Audience** is who may use the app:
   - Choose **Personal** if you see it. Only your own account can use the app, and the sign-in
     keeps working.
   - Otherwise choose **External**.
4. Contact email: your own address. Agree to the policy and press **Create**.

**Only if you chose External:** open **Audience** in the menu on the left, find **Test users**,
press **Add users**, and add your own Gmail address. Without this Google refuses to let you in.

## 4. Get the client ID and secret

1. Open <https://console.cloud.google.com/auth/clients> and press **Create client**.
2. Application type: **Desktop app**. Name: `Toby`.
3. If there is a box called **Use this client for an AI-powered agent**, tick it, because that's
   what Toby is. It gives Toby no extra access.
4. Press **Create**. Google shows the **client ID** (it ends with `.apps.googleusercontent.com`)
   and the **client secret**.

**Keep that window open until step 5 is done.** Google shows the secret only once. If you lose
it, open the client again and press **Add secret** to get a new one.

## 5. Connect Toby

Open a terminal and run:

```
toby connect gmail
```

1. Paste the client ID and press Enter.
2. Paste the client secret and press Enter. Nothing appears while you paste. That's normal.
3. Your browser opens Google's page. Choose your account.
4. If Google says it **hasn't verified this app**, that's expected with External: the app is
   yours. Press **Continue** (it may be under **Advanced**).
5. Tick the permissions you're happy with and press **Continue**.

The page says "Got it." and the terminal says Gmail is connected. For the calendar and Drive, run these. They
won't ask for the ID again:

```
toby connect calendar
toby connect drive
```

Had you already connected Gmail before Toby knew Drive? Do step 2 for Drive, then only run the last line.

Try asking Toby: *"any unread mail from this week?"* or *"when am I free tomorrow?"*

## What Toby asks for, and why

| Permission on Google's page | What Toby uses it for |
|---|---|
| View your email messages and settings | search and read mail |
| Manage drafts and send emails | write drafts, and send after you press Allow |
| See, create, change and delete events on calendars you own | show your day, find free time, add events (it just does, unless you set it to Ask) |
| See and download all your Google Drive files | find and read files |
| See, edit, create and delete only the specific files you use with this app | make a document or a sheet, add to it and share it, after you press Allow |

Google bundles some of these together. Toby has no way to delete mail, or to change or delete
events, even where Google's wording allows it. In Drive he can only change files he made himself, and he never
deletes one.

## Where things are kept

- The sign-in and the client secret: Windows Credential Manager, never in a file.
- The client ID: `%USERPROFILE%\.toby\oauth_clients.json`. It isn't secret.
- Mail that Toby reads for you goes to the AI service that runs Toby's brain (Groq), like
  everything else you ask about. If you don't want that, don't connect Gmail.

## When something goes wrong

| You see | Do this |
|---|---|
| "Access blocked" or `access_denied` | External only: add your address under **Audience → Test users** (step 3) |
| `client_user_mismatch` | Personal only: sign in with the same account that made the project |
| `invalid_client`, or a rejected secret | Run `toby connect gmail --new-app` and paste both again |
| "API has not been used in project … or it is disabled" | Do step 2, wait a minute, try again |
| "Google ended the gmail sign-in" about once a week | Google does this to External apps in testing, after 7 days. Run `toby connect gmail` again, or press **Publish app** under **Audience** and reconnect |

## Undo it

`toby disconnect gmail` removes the sign-in from your PC. When no Google service is left
connected, it also cancels Toby's access at Google. You can check that yourself at
<https://myaccount.google.com/connections>. To remove everything, delete the project in the
Google console.
