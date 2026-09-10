# Pre-publication checklist

- [x] Confirm that the repository is intentionally being published without a license for now; default copyright restrictions apply.
- [ ] Confirm the Nord Projects attribution and independent-implementation statement in the root README.
- [ ] Review all source and commit metadata for names/email addresses intended to be public.
- [ ] Review `software/systemd/*.example` and replace every `@...@` token before installation.
- [ ] Decide whether exposing the unauthenticated control API beyond loopback is acceptable.
- [ ] Confirm the two UI screenshots are owned by the repository publisher and safe to publish.
- [ ] Add only mechanical/CAD files whose ownership and license are known.
- [ ] Re-run automated secret scanning immediately before creating the GitHub repository.
- [ ] Confirm generated frontend output, dependency directories, runtime configuration, and virtual environments remain untracked.
