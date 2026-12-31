# Connect Notion

This takes about 3 minutes. You make a **key** on Notion (they call it an API token) and paste it into Toby once. You choose which
pages it can see.

## 1. Make the key

You need to be the owner of the Notion workspace. In your own workspace you are.

1. Open <https://app.notion.com/developers/connections> and sign in.
2. On the tab **Developer connections**, press **New connection**.
3. Name: `Toby`. Under **Authentication method** choose **API token**. Press **Create connection**.
4. On its tab **Configuration**, leave **read content** and **insert content** on. You can turn the others off: Toby doesn't use them.
5. On the same tab, copy the **API token**.

## 2. Choose the pages

A new connection sees nothing. Open its tab **Content access**, press **Edit access** and tick the pages for Toby. What is inside such a
page comes along.

Later, from Notion itself: open the page → **•••** at the top right → **Connections** → **Add connection** → **Toby**.

## 3. Give it to Toby

Open a terminal and run:

```
toby connect notion
```

Paste the key and press Enter. Nothing appears while you paste. That's normal.

Try: *"find my reading list in Notion"*, *"what does it say?"*, or *"add Dune to my reading list in Notion"*.

## What Toby does with it

| | |
|---|---|
| Finds pages by their title, and reads them | by itself, when you ask for it |
| Makes a page, or adds text to the end of one | asks you every time, with the page's name and the whole text |
| Changes or deletes what's there | never: he can't |

Notion only searches titles, not what is in the pages.

## Where the key is kept

In Windows Credential Manager, never in a file. The AI never sees it. What Toby reads for you does go to the AI service that
runs his brain (Groq), like everything else you ask about.

## Undo it

`toby disconnect notion` removes the key from your PC. To end the key itself, delete the connection on the page from step 1.
