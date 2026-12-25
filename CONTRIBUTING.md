# Contributing to Lend

Anyone can suggest a change. The maintainer reviews it, merges it to `main` and makes
releases.

1. [Open an issue](https://github.com/alenjosesr/lend/issues/new) that says what is wrong or
   what you'd like. For anything bigger than a small fix, wait for an answer before you
   write code.
2. Fork the repository and make the change on a branch.
3. Run `make test lint`. Add a test that fails without your change.
4. Open a pull request to `main` that names the issue, for example `Fixes #12`.

Please don't change the version or push tags: only the maintainer releases.

Leave out anything private, such as the names of work sites. Report security problems
[privately](https://github.com/alenjosesr/lend/security/advisories/new).

Setting up, the container test and the release steps are in
[the documentation](https://alenjosesr.github.io/lend/project/contributing/).
