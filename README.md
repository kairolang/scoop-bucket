# Scoop bucket for Kairo

[Kairo](https://www.kairolang.org/) is a statically typed systems language for C and C++ interop.

```
scoop bucket add kairolang https://github.com/kairolang/scoop-bucket
scoop install kairolang/kairo
```

The manifest installs the `kairo` compiler, the clang-compatible driver `kcc` and the other Kairo tools from the
archives of the [releases](https://github.com/kairolang/kairo/releases). To remove it: `scoop uninstall kairo`, then
`scoop bucket rm kairolang`.

The manifest is generated for each release; report problems in the
[Kairo repository](https://github.com/kairolang/kairo/issues).

A workflow updates the manifest after each Kairo release. GitHub turns its schedule off after 60 days without activity; to start it by hand, open the Actions tab, pick `update`, enable it if it is off, and choose "Run workflow".
