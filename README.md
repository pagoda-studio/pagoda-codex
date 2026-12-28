# Pagoda for Codex

Turn your bot’s documentation and configuration into questions you can check. Pagoda shows where each expected answer came from and flags gaps for you to review.

## Install with one message

Open Codex and paste this request.

```text
Install the Pagoda plugin from https://github.com/pagoda-studio/pagoda-codex using its Codex marketplace. Verify that pagoda@pagoda-studio is enabled, then stop.
```

Check that the source is **pagoda-studio/pagoda-codex** before approving installation. If your organization manages plugins, you may need your administrator to allow this marketplace.

## Try it in your project

Open the project you want to review and send this message.

```text
Use Pagoda to draft three questions for my bot. Ask which files you can read first. Show me the expected answers, the sources and any gaps. Do not upload anything to Pagoda or run a test.
```

Choose only files you are allowed to share with your coding assistant. Exclude secrets, customer records, transcripts and private prompts. The included local helper uses Python 3.11 or later and has no third-party dependencies. You can draft without a Pagoda account.

## Connect a workspace when you’re ready

Installation adds the skill to your Codex profile. It includes no workspace address or sign-in credentials. To register a draft, sign in to the workspace your Pagoda contact provided. Copy its MCP address and ask Codex to help you connect for suite review. Keep passwords and sign-in codes out of chat.

Check the exact upload before sharing it. The workspace owner approves the revision in the browser. Registration uses zero test attempts. Running a chat requires separate access and an explicit request.

<details>
<summary>Install or verify with the Codex CLI</summary>

Use a Codex version with plugin marketplace support. The commands below were checked with Codex CLI 0.180.0.

```sh
codex plugin marketplace add pagoda-studio/pagoda-codex
codex plugin add pagoda@pagoda-studio
codex plugin list --marketplace pagoda-studio
```

Look for **installed, enabled**. If you have already added the marketplace, skip the first command. To pin this version on a fresh installation, add `--ref v0.15.0` to the first command. Restart Codex if the skill does not appear.

Use one installation method. If you already have the standalone skill or a private Pagoda plugin, check with the person who manages your setup before installing a second copy.

</details>

<details>
<summary>Remove Pagoda</summary>

If you connected a workspace, sign in there and choose **Coding clients → Disconnect Codex** to revoke access. To remove this plugin and its dedicated marketplace from your Codex profile, run the following commands.

```sh
codex plugin remove pagoda@pagoda-studio
codex plugin marketplace remove pagoda-studio
```

</details>
