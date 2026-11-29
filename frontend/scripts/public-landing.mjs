const title = 'Learning Management System for Training Institutes | Brolly LMS';
const description = 'Manage students, trainers, courses, Zoom recordings and AI-assisted learning insights with Brolly LMS, a unified learning management system for training institutes.';

function escapeHtml(value) {
  return value.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;');
}

export default function publicLanding(base, siteOrigin) {
  const configured = new URL(siteOrigin || (base === '/' ? 'https://student.digitalbrolly.com' : 'https://brollysolutions.in'));
  if (!['http:', 'https:'].includes(configured.protocol) || configured.pathname !== '/' ||
      configured.username || configured.password || configured.search || configured.hash) {
    throw new Error('VITE_PUBLIC_SITE_ORIGIN must be an HTTP(S) origin without a path.');
  }

  const canonical = new URL(base, configured).href;
  const image = new URL('brand/brolly-social.png', canonical).href;
  const organization = canonical + '#organization';
  const schema = {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'Organization', '@id': organization, name: 'Brolly LMS', url: canonical, logo: new URL('brand/brolly-icon.svg', canonical).href },
      { '@type': 'WebSite', url: canonical, name: 'Brolly LMS', publisher: { '@id': organization } },
      { '@type': 'SoftwareApplication', name: 'Brolly LMS', url: canonical, description,
        applicationCategory: 'EducationalApplication', operatingSystem: 'Web browser',
        publisher: { '@id': organization }, image },
    ],
  };

  function configure(server) {
    server.middlewares.use((req, res, next) => {
      const [pathname, query] = (req.url || '').split(/\?(.*)/s);
      const route = pathname.startsWith(base) ? pathname.slice(base.length) : null;
      if (route && (req.method === 'GET' || req.method === 'HEAD')) {
        const workspace = route === 'workspace.html' ||
          (!/^(?:@|(?:api|assets|brand|fonts|monaco|src|static|media|django-admin)(?:\/|$))/.test(route) &&
           !route.replace(/\/$/, '').split('/').at(-1).includes('.'));
        if (workspace) {
          res.setHeader('X-Robots-Tag', 'noindex, nofollow');
          req.url = base + 'workspace.html' + (query ? '?' + query : '');
        }
      }
      next();
    });
  }

  return {
    name: 'brolly-public-landing',
    configureServer: configure,
    configurePreviewServer: configure,
    transformIndexHtml: {
      order: 'pre',
      handler(html, context) {
        if (!context.filename.endsWith('index.html')) return html;
        return html
          .replaceAll('%LANDING_TITLE%', () => escapeHtml(title))
          .replaceAll('%LANDING_DESCRIPTION%', () => escapeHtml(description))
          .replaceAll('%LANDING_URL%', () => escapeHtml(canonical))
          .replaceAll('%LANDING_IMAGE%', () => escapeHtml(image))
          .replace('%LANDING_SCHEMA%', () => JSON.stringify(schema).replaceAll('<', '\\u003c'));
      },
    },
    generateBundle() {
      this.emitFile({
        type: 'asset', fileName: 'sitemap.xml',
        source: `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>${canonical}</loc></url></urlset>\n`,
      });
      if (base === '/') this.emitFile({
        type: 'asset', fileName: 'robots.txt',
        source: `User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /django-admin/\nSitemap: ${canonical}sitemap.xml\n`,
      });
    },
  };
}
