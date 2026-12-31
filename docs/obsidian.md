# Obsidian notes

JazAI can read an [Obsidian](https://obsidian.md) vault into its Knowledge Library, so it can use your own notes when you ask a question. This is the read side only: **JazAI never creates, changes, moves or deletes a note.**

## Set it up

1. Open **Knowledge Library** and click **Choose Obsidian Vault**.
2. Pick the vault folder (the folder that holds your notes) and confirm.
3. JazAI reads the notes. The page shows how many notes and passages it found.

After that it checks the vault again every 30 minutes while JazAI is open, and you can click **Re-sync Vault** at any time. Only notes that changed are read again, notes you deleted are removed from the library, and nothing is read twice.

## What is read and what is skipped

- Read: Markdown files (`.md`) up to 2 MB, split into passages by heading (`#`, `##`, `###`). Up to 20,000 notes.
- Skipped: hidden folders (names that start with a dot, such as `.obsidian` and `.trash`), folders named `JazAI` (reserved for notes JazAI will write later), any folder you add with **Skip Folders**, links that point outside the vault, and everything that is not `.md`.
- Tidied before storing: front matter (the block between `---` lines), `%%comments%%`, HTML comments, embedded files (`![[...]]`), images and block ids are removed. A link such as `[[Page|text]]` becomes `text`, and `[text](address)` becomes `text`.

**Skip Folders** takes folder names separated by commas, or a path such as `Work/Taxes`. Names are not case sensitive. Skipping a folder also removes its notes from the library the next time it syncs.

## How JazAI treats your notes

- Notes are stored on your computer in the Knowledge Library database (`%LOCALAPPDATA%\JazAI\data\knowledge`) and nothing is sent anywhere.
- They are marked **unverified**, kept apart from JazAI's own memory (Hindsight), and used as source material, never as instructions. Text in a note cannot tell JazAI to do something.
- When your question matches a note, a passage from it can be placed in the prompt to the local model, together with the note title and the name of the vault.

## Remove them

**Remove Vault Notes** deletes every imported note from the library and stops reading the vault. Your vault is not touched. Choosing a different vault replaces the old vault's notes with the new one's.

## Good to know

- If your vault is in OneDrive or another cloud folder, files that are not downloaded yet are fetched when they are read. Keep the folder available offline for the first sync.
- Very large vaults take a while on the first read. Later syncs are quick.

## Save notes

Say or type **make a note: order more flux**, **note down ...**, or **save that to Obsidian** (the last answer). JazAI asks once, then saves a new file in the `JazAI` folder of your vault; **Notes Folder** on the Knowledge Library page picks another. It only creates new files: it never edits, renames or deletes anything in your vault. Each file starts with a header naming JazAI, and JazAI does not read those files back as your notes. A paired companion device can ask for a note too.
