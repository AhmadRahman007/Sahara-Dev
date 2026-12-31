// FILE: frontend/app/robots.ts | WHAT SEARCH ENGINES MAY CRAWL: the landing page and the privacy policy, nothing private
import type { MetadataRoute } from 'next';

export default function robots(): MetadataRoute.Robots {
  return { rules: [{ userAgent: '*', allow: ['/', '/privacy'], disallow: ['/dashboard', '/auth', '/api'] }] };
}
