import { Heart, Send } from 'lucide-react';
import SiteBrand from './SiteBrand';
import CreatorLinks from './CreatorLinks';
import { localPreview } from './lib/preview';
import './footer.css';

const destinations = [
  ['explore', 'Skill & Tool', 'Skills & Tools'],
  ['prompts', 'Prompt AI', 'AI Prompts'],
  ['tutorial', 'Tutorial', 'Tutorials'],
  ['market', 'Marketplace', 'Marketplace'],
];

export default function CatalogFooter({ lang, onSelect, onHome, support, children }) {
  const en = lang === 'en';
  return <footer className="catalog-footer">
    <div className="foot-inner">
      <div className="foot-main">
        <div>
          <button type="button" className="foot-home" onClick={onHome}>
            <SiteBrand lang={lang}/>
          </button>
          <p>{en ? 'AI tools, prompts, and hands-on tutorials curated by Skyzee.' :
            'Pilihan tool, prompt, dan tutorial praktis untuk belajar AI bersama Skyzee.'}</p>
        </div>
        <nav aria-label={en?'Explore the catalog':'Jelajahi katalog'}>
          <h3>{en?'Explore':'Jelajahi'}</h3>
          <div>{destinations.map(([tab,id,english]) =>
            <button key={tab} type="button" onClick={()=>onSelect(tab)}>{en?english:id}</button>
          )}</div>
        </nav>
        <div>
          <h3>{en?'Creator':'Kreator'}</h3>
          <div className="foot-actions">
            <button type="button" className="v-foot-support" onClick={support}>
              <Heart aria-hidden="true"/>{en?'Support Me':'Support Saya'}
            </button>
            <CreatorLinks/>
          </div>
        </div>
      </div>
      <div className="foot-credit">
        <span>© {new Date().getFullYear()} Belajar AI {en?'by':'oleh'} Skyzee</span>
        <a href={localPreview?'/bot-preview':'https://t.me/BelajarAI_SkyBOT'} target="_blank" rel="noopener noreferrer">
          <Send aria-hidden="true"/>@BelajarAI_SkyBOT
        </a>
      </div>
      {children && <div className="foot-demo">{children}</div>}
    </div>
  </footer>;
}
