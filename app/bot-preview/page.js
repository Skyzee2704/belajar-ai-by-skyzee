import { notFound } from 'next/navigation';
import { localPreview } from '../lib/preview';
import Simulator from './Simulator';

export default function BotPreview() {
  if (!localPreview) notFound();
  return <Simulator />;
}
