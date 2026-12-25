// Lend's documentation. Published at https://alenjosesr.github.io/lend/ by
// .github/workflows/docs.yml. The home page is the first page of the documentation.
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import starlightLinksValidator from 'starlight-links-validator';

const repo = 'https://github.com/alenjosesr/lend';
const description = "Use your Mac's connection on your phone, VPN included.";

export default defineConfig({
	site: 'https://alenjosesr.github.io',
	base: '/lend',
	trailingSlash: 'always',
	integrations: [
		starlight({
			title: 'Lend',
			description,
			// The title is written next to the logo, so the logo itself is decorative.
			logo: { src: './src/assets/logo.svg', alt: '' },
			favicon: '/favicon.svg',
			social: [{ icon: 'github', label: 'GitHub', href: repo }],
			editLink: { baseUrl: `${repo}/edit/main/site/` },
			lastUpdated: false,
			credits: false,
			tableOfContents: { minHeadingLevel: 2, maxHeadingLevel: 3 },
			customCss: [
				'@fontsource/inter/latin-400.css',
				'@fontsource/inter/latin-500.css',
				'@fontsource/inter/latin-600.css',
				'@fontsource/archivo/latin-700.css',
				'@fontsource/archivo/latin-800.css',
				'@fontsource/jetbrains-mono/latin-400.css',
				'@fontsource/jetbrains-mono/latin-500.css',
				'./src/styles/theme.css',
			],
			head: [
				{ tag: 'meta', attrs: { property: 'og:image', content: `${repo.replace('github.com', 'raw.githubusercontent.com')}/main/docs/images/social-preview.png` } },
				{ tag: 'meta', attrs: { property: 'og:image:width', content: '1280' } },
				{ tag: 'meta', attrs: { property: 'og:image:height', content: '640' } },
				{ tag: 'meta', attrs: { property: 'og:image:alt', content: "Lend: your Mac's connection, on your phone. VPN included." } },
				{ tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
			],
			expressiveCode: {
				themes: ['github-dark', 'github-light'],
				styleOverrides: {
					borderRadius: '10px',
					borderColor: 'var(--mg-rule)',
					codeFontFamily: "'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, monospace",
					uiFontFamily: "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif",
					codeBackground: 'var(--mg-code-bg)',
					frames: {
						editorTabBarBackground: 'var(--mg-surface-2)',
						editorActiveTabBackground: 'var(--mg-code-bg)',
						editorActiveTabIndicatorTopColor: 'var(--mg-accent)',
						terminalBackground: 'var(--mg-code-bg)',
						terminalTitlebarBackground: 'var(--mg-surface-2)',
						terminalTitlebarBorderBottomColor: 'var(--mg-rule)',
						frameBoxShadowCssValue: 'none',
					},
				},
			},
			plugins: [starlightLinksValidator({ errorOnInvalidHashes: true, errorOnLocalLinks: true })],
			sidebar: [
				{
					label: 'Start here',
					items: [
						{ label: 'What Lend is', link: '/' },
						{ label: 'Install', slug: 'start/install' },
						{ label: 'Connect a phone', slug: 'start/connect-a-phone' },
						{ label: 'Stop and undo', slug: 'start/stop-and-undo', badge: { text: 'Read this', variant: 'caution' } },
					],
				},
				{
					label: 'Use it',
					items: [
						{ label: 'The terminal screen', slug: 'use/screen' },
						{ label: 'Phones and time', slug: 'use/phones-and-time' },
						{ label: 'Troubleshooting', slug: 'use/troubleshooting' },
					],
				},
				{
					label: 'Understand it',
					items: [
						{ label: 'How it works', slug: 'understand/how-it-works' },
						{ label: 'Privacy and safety', slug: 'understand/privacy-and-safety' },
						{ label: 'Work VPNs', slug: 'understand/work-vpns' },
						{ label: 'Limits', slug: 'understand/limits' },
					],
				},
				{
					label: 'Reference',
					items: [
						{ label: 'Commands', slug: 'reference/commands' },
						{ label: 'Status for scripts', slug: 'reference/status-json' },
						{ label: 'Files', slug: 'reference/files' },
					],
				},
				{
					label: 'Project',
					items: [
						{ label: 'Changelog', slug: 'project/changelog' },
						{ label: 'Roadmap', slug: 'project/roadmap' },
						{ label: 'Contributing', slug: 'project/contributing' },
					],
				},
			],
		}),
	],
});
