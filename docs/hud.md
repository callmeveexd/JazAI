# Status ring

The Chat page shows a small ring with two chips: what JazAI is doing now (ONLINE, LISTENING, THINKING, SPEAKING, OFFLINE) and the model in use.

- **Listening** while you hold the talk button, **thinking** while the answer is being written, **speaking** while a reply is read aloud.
- The voice helper does not say when it finishes talking, so SPEAKING lasts about as long as the reply takes to say. **Stop voice** returns to ONLINE at once.
- It is drawn with Qt only. The animation runs only while the Chat page is visible, and slowly when idle.
