export default function SiteBrand({ lang, subtitle }) {
  return <span className="site-brand">
    <img src="/skyzee-pilot.svg" width="40" height="40" alt=""/>
    <span>Belajar <b>AI</b><small>{subtitle ?? (lang === 'en' ? 'by Skyzee' : 'oleh Skyzee')}</small></span>
  </span>;
}
