// Makes the changelog page from CHANGELOG.md, so there is only one to write.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const site = new URL('..', import.meta.url);
const text = readFileSync(new URL('../CHANGELOG.md', site), 'utf8').replace(/^# .*\n+/, '');
mkdirSync(new URL('src/content/docs/project/', site), { recursive: true });
writeFileSync(
	new URL('src/content/docs/project/changelog.md', site),
	`---\ntitle: Changelog\ndescription: What changed in each version of Lend.\neditUrl: https://github.com/alenjosesr/lend/edit/main/CHANGELOG.md\n---\n\n${text}`,
);
