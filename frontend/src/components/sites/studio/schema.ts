export type FontStyleId =
  | 'editorial'
  | 'modern'
  | 'geometric'
  | 'classic'
  | 'sans'
  | 'serif'
  | 'mono'

export type PageWidthId = 'narrow' | 'standard' | 'wide'
export type ButtonRadiusId = 'sharp' | 'rounded' | 'pill'
export type HeaderStyleId = 'solid' | 'glass' | 'minimal'

export type SiteComponentType =
  | 'Hero'
  | 'StatsStrip'
  | 'FeatureGrid'
  | 'ScheduleBlock'
  | 'TeamBlock'
  | 'FaqBlock'
  | 'ContactBanner'
  | 'TextBlock'
  | 'ColumnsBlock'
  | 'ImageBlock'
  | 'ButtonBlock'
  | 'SpacerBlock'

export interface SiteRootProps {
  title?: string
  brandName?: string
  brandTagline?: string
  logoUrl?: string
  backgroundColor?: string
  surfaceColor?: string
  textColor?: string
  primaryColor?: string
  accentColor?: string
  fontFamily?: FontStyleId
  pageWidth?: PageWidthId
  buttonRadius?: ButtonRadiusId
  headerStyle?: HeaderStyleId
  announcementText?: string
  announcementHref?: string
  navCtaLabel?: string
  navCtaUrl?: string
}

export interface SiteSection {
  type: SiteComponentType | string
  props: Record<string, string>
}

export interface SitePageData {
  root: {
    props: SiteRootProps
  }
  content: SiteSection[]
  zones?: Record<string, SiteSection[]>
}

export interface BrandPalette {
  id: string
  name: string
  description: string
  backgroundColor: string
  surfaceColor: string
  textColor: string
  primaryColor: string
  accentColor: string
  darkBandBg: string
  darkBandText: string
}

export const BRAND_PALETTES: BrandPalette[] = [
  {
    id: 'uniuyo-emerald',
    name: 'UNIUYO Emerald & Gold',
    description: 'Prestigious institutional green with ceremonial gold accents',
    backgroundColor: '#F7FAF8',
    surfaceColor: '#FFFFFF',
    textColor: '#0C1F16',
    primaryColor: '#0B4F32',
    accentColor: '#D4A017',
    darkBandBg: '#07291A',
    darkBandText: '#F8FAF8',
  },
  {
    id: 'midnight-tech',
    name: 'Midnight Computing',
    description: 'Deep slate navy with vibrant emerald and warm amber',
    backgroundColor: '#F8FAFC',
    surfaceColor: '#FFFFFF',
    textColor: '#0F172A',
    primaryColor: '#0B132B',
    accentColor: '#10B981',
    darkBandBg: '#0B132B',
    darkBandText: '#F8FAFC',
  },
  {
    id: 'oxford-navy',
    name: 'Academic Navy & Brass',
    description: 'Classic university navy paired with warm gold highlights',
    backgroundColor: '#F6F8FC',
    surfaceColor: '#FFFFFF',
    textColor: '#111C33',
    primaryColor: '#162A52',
    accentColor: '#C4922B',
    darkBandBg: '#0E1B36',
    darkBandText: '#F8FAFC',
  },
  {
    id: 'warm-editorial',
    name: 'Terracotta Editorial',
    description: 'Warm cream paper with espresso ink and terracotta accents',
    backgroundColor: '#FDFBF7',
    surfaceColor: '#FFFFFF',
    textColor: '#2B1D19',
    primaryColor: '#2B1D19',
    accentColor: '#C45A3B',
    darkBandBg: '#241714',
    darkBandText: '#FDFBF7',
  },
  {
    id: 'obsidian-amber',
    name: 'Obsidian Commerce',
    description: 'Sharp monochrome storefront with electric amber highlights',
    backgroundColor: '#F7F7F5',
    surfaceColor: '#FFFFFF',
    textColor: '#111111',
    primaryColor: '#111111',
    accentColor: '#D97706',
    darkBandBg: '#111111',
    darkBandText: '#FFFFFF',
  },
  {
    id: 'swiss-forest',
    name: 'Stone & Deep Forest',
    description: 'Calm advisory studio aesthetic with restrained brass accents',
    backgroundColor: '#F6F4EF',
    surfaceColor: '#FFFFFF',
    textColor: '#18181B',
    primaryColor: '#1B4332',
    accentColor: '#A3824C',
    darkBandBg: '#18181B',
    darkBandText: '#F6F4EF',
  },
]

export interface FontPairing {
  id: 'editorial' | 'modern' | 'geometric' | 'classic'
  name: string
  subtitle: string
  headingFont: string
  bodyFont: string
}

export const FONT_PAIRINGS: FontPairing[] = [
  {
    id: 'editorial',
    name: 'Editorial Prestige',
    subtitle: 'Instrument Serif + Plus Jakarta Sans',
    headingFont: '"Instrument Serif", Georgia, serif',
    bodyFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
  },
  {
    id: 'geometric',
    name: 'Modern Tech',
    subtitle: 'Space Grotesk + Geist',
    headingFont: '"Space Grotesk", "Plus Jakarta Sans", system-ui, sans-serif',
    bodyFont: '"Geist", "Plus Jakarta Sans", system-ui, sans-serif',
  },
  {
    id: 'classic',
    name: 'Academic Classic',
    subtitle: 'Newsreader + Plus Jakarta Sans',
    headingFont: '"Newsreader", Georgia, serif',
    bodyFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
  },
  {
    id: 'modern',
    name: 'Clean Contemporary',
    subtitle: 'Plus Jakarta Sans + Geist',
    headingFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
    bodyFont: '"Geist", system-ui, sans-serif',
  },
]

export function resolveFontStacks(fontFamily: string | undefined): {
  headingFont: string
  bodyFont: string
} {
  switch (fontFamily) {
    case 'editorial':
      return {
        headingFont: '"Instrument Serif", Georgia, serif',
        bodyFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
      }
    case 'geometric':
      return {
        headingFont: '"Space Grotesk", "Plus Jakarta Sans", system-ui, sans-serif',
        bodyFont: '"Geist", "Plus Jakarta Sans", system-ui, sans-serif',
      }
    case 'classic':
    case 'serif':
      return {
        headingFont: '"Newsreader", Georgia, serif',
        bodyFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
      }
    case 'mono':
      return {
        headingFont: '"Space Grotesk", ui-monospace, monospace',
        bodyFont: '"Geist Mono", ui-monospace, monospace',
      }
    case 'modern':
    case 'sans':
    default:
      return {
        headingFont: '"Plus Jakarta Sans", "Geist", system-ui, sans-serif',
        bodyFont: '"Geist", "Plus Jakarta Sans", system-ui, sans-serif',
      }
  }
}

export function safeColor(value: unknown, fallback: string): string {
  if (typeof value !== 'string') return fallback
  const candidate = value.trim()
  if (
    /^#[\da-f]{3,8}$/i.test(candidate) ||
    /^[a-z]+$/i.test(candidate) ||
    /^rgba?\([\d.%\s,]+\)$/i.test(candidate)
  ) {
    return candidate
  }
  return fallback
}

const RELATIVE_ASSET_RE = /^\/[a-zA-Z0-9._/-]{1,200}$/

export function safeAssetUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const candidate = value.trim()
  if (!candidate) return null
  if (RELATIVE_ASSET_RE.test(candidate) && !candidate.includes('..') && !candidate.includes('//')) {
    return candidate
  }
  try {
    const url = new URL(candidate)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

export function isLightColor(hex: string): boolean {
  const clean = hex.trim().replace('#', '')
  if (!/^[\da-f]{3}$|^[\da-f]{6}$/i.test(clean)) return true
  const full =
    clean.length === 3
      ? clean
          .split('')
          .map((ch) => ch + ch)
          .join('')
      : clean
  const r = Number.parseInt(full.slice(0, 2), 16)
  const g = Number.parseInt(full.slice(2, 4), 16)
  const b = Number.parseInt(full.slice(4, 6), 16)
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
  return luminance > 0.58
}

export function buttonRadiusClass(radius: string | undefined): string {
  if (radius === 'sharp') return 'rounded-md'
  if (radius === 'pill') return 'rounded-full'
  return 'rounded-xl'
}

export function containerMaxWidthClass(width: string | undefined): string {
  if (width === 'narrow') return 'max-w-4xl'
  if (width === 'wide') return 'max-w-7xl'
  return 'max-w-6xl'
}

export type FieldKind = 'text' | 'textarea' | 'color' | 'url' | 'select'

export interface InspectorField {
  key: string
  label: string
  kind: FieldKind
  placeholder?: string
  options?: { label: string; value: string }[]
  group?: string
}

export interface SectionDefinition {
  type: SiteComponentType
  label: string
  category: 'Signature' | 'Content' | 'Layout'
  description: string
  defaultProps: Record<string, string>
  fields: InspectorField[]
}

export const SECTION_CATALOG: SectionDefinition[] = [
  {
    type: 'Hero',
    label: 'Hero Banner',
    category: 'Signature',
    description: 'Editorial split or centered opening section with dual CTAs and trust badge.',
    defaultProps: {
      eyebrow: 'Official Portal',
      title: 'A prestigious home for your organization',
      subtitle: 'Introduce your mission, highlight upcoming milestones, and guide visitors directly to open collections.',
      badgeText: 'Verified bank transfer & instant PDF receipts',
      primaryCtaLabel: 'View Open Collections',
      primaryCtaUrl: '#collections-heading',
      secondaryCtaLabel: 'See Schedule',
      secondaryCtaUrl: '#schedule',
      imageUrl: '',
      backgroundColor: '#0B4F32',
      textColor: '#F8FAF8',
      accentColor: '#D4A017',
      alignment: 'left',
      layout: 'split',
      surfaceStyle: 'grid',
      spacing: 'spacious',
      headingSize: 'large',
    },
    fields: [
      { key: 'eyebrow', label: 'Eyebrow tag', kind: 'text', placeholder: 'Official Portal' },
      { key: 'title', label: 'Main headline', kind: 'text' },
      { key: 'subtitle', label: 'Lead description', kind: 'textarea' },
      { key: 'badgeText', label: 'Trust badge', kind: 'text', placeholder: 'Instant official PDF receipts' },
      { key: 'primaryCtaLabel', label: 'Primary CTA label', kind: 'text' },
      { key: 'primaryCtaUrl', label: 'Primary CTA link', kind: 'url', placeholder: '#collections-heading' },
      { key: 'secondaryCtaLabel', label: 'Secondary CTA label', kind: 'text' },
      { key: 'secondaryCtaUrl', label: 'Secondary CTA link', kind: 'url', placeholder: '#schedule' },
      { key: 'imageUrl', label: 'Hero photo URL (optional)', kind: 'url', placeholder: 'https://...' },
      {
        key: 'layout',
        label: 'Layout style',
        kind: 'select',
        options: [
          { label: 'Split showcase', value: 'split' },
          { label: 'Centered spotlight', value: 'centered' },
          { label: 'Editorial frame', value: 'editorial' },
          { label: 'Compact banner', value: 'banner' },
        ],
      },
      {
        key: 'surfaceStyle',
        label: 'Surface texture',
        kind: 'select',
        options: [
          { label: 'Architectural grid', value: 'grid' },
          { label: 'Soft glow gradient', value: 'gradient' },
          { label: 'Clean solid', value: 'solid' },
        ],
      },
      {
        key: 'headingSize',
        label: 'Headline scale',
        kind: 'select',
        options: [
          { label: 'Small', value: 'small' },
          { label: 'Medium', value: 'medium' },
          { label: 'Large', value: 'large' },
        ],
      },
      {
        key: 'spacing',
        label: 'Vertical spacing',
        kind: 'select',
        options: [
          { label: 'Compact', value: 'compact' },
          { label: 'Comfortable', value: 'comfortable' },
          { label: 'Spacious', value: 'spacious' },
        ],
      },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'StatsStrip',
    label: 'Stats & Proof Strip',
    category: 'Signature',
    description: 'Up to 4 crisp institutional metrics or trust highlights.',
    defaultProps: {
      stat1Value: '1,400+',
      stat1Label: 'Active Members',
      stat2Value: '100%',
      stat2Label: 'Verified Receipts',
      stat3Value: '< 2 min',
      stat3Label: 'Bank Transfer Checkout',
      stat4Value: '24/7',
      stat4Label: 'Web & WhatsApp',
      backgroundColor: '#FFFFFF',
      textColor: '#0C1F16',
      accentColor: '#0B4F32',
    },
    fields: [
      { key: 'stat1Value', label: 'Metric 1 value', kind: 'text' },
      { key: 'stat1Label', label: 'Metric 1 label', kind: 'text' },
      { key: 'stat2Value', label: 'Metric 2 value', kind: 'text' },
      { key: 'stat2Label', label: 'Metric 2 label', kind: 'text' },
      { key: 'stat3Value', label: 'Metric 3 value', kind: 'text' },
      { key: 'stat3Label', label: 'Metric 3 label', kind: 'text' },
      { key: 'stat4Value', label: 'Metric 4 value', kind: 'text' },
      { key: 'stat4Label', label: 'Metric 4 label', kind: 'text' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'FeatureGrid',
    label: '3-Card Highlights Grid',
    category: 'Signature',
    description: 'Three elevated bento cards for programs, services, or guarantees.',
    defaultProps: {
      eyebrow: 'Key Highlights',
      title: 'Everything in one verified place',
      subtitle: 'Give visitors clear context before they choose a collection.',
      card1Tag: '01 · DUES',
      card1Title: 'Instant PDF receipts',
      card1Body: 'Automatic numbered receipts tied directly to your payer details.',
      card2Tag: '02 · EVENTS',
      card2Title: 'Socials & flagship nights',
      card2Body: 'Reserve passes for dinner nights, workshops, and community gatherings.',
      card3Tag: '03 · SUPPORT',
      card3Title: 'Transparent reconciliation',
      card3Body: 'Clear fee settings and optional historical teller verification.',
      backgroundColor: '#F7FAF8',
      textColor: '#0C1F16',
      accentColor: '#0B4F32',
    },
    fields: [
      { key: 'eyebrow', label: 'Section eyebrow', kind: 'text' },
      { key: 'title', label: 'Section heading', kind: 'text' },
      { key: 'subtitle', label: 'Section subtitle', kind: 'textarea' },
      { key: 'card1Tag', label: 'Card 1 tag', kind: 'text' },
      { key: 'card1Title', label: 'Card 1 heading', kind: 'text' },
      { key: 'card1Body', label: 'Card 1 description', kind: 'textarea' },
      { key: 'card2Tag', label: 'Card 2 tag', kind: 'text' },
      { key: 'card2Title', label: 'Card 2 heading', kind: 'text' },
      { key: 'card2Body', label: 'Card 2 description', kind: 'textarea' },
      { key: 'card3Tag', label: 'Card 3 tag', kind: 'text' },
      { key: 'card3Title', label: 'Card 3 heading', kind: 'text' },
      { key: 'card3Body', label: 'Card 3 description', kind: 'textarea' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'ScheduleBlock',
    label: 'Events & Calendar',
    category: 'Signature',
    description: 'Structured timeline of upcoming socials, deadlines, and workshops.',
    defaultProps: {
      eyebrow: 'Calendar',
      title: 'Upcoming events & deadlines',
      subtitle: 'Stay ahead of key session dates, socials, and clearance windows.',
      event1Date: 'OCT 18',
      event1Title: 'Orientation & Welcome Mixer',
      event1Meta: 'Main Auditorium · 10:00 AM',
      event1Body: 'Welcome session, mentorship pairing, and community onboarding.',
      event2Date: 'NOV 20',
      event2Title: 'Annual Tech Week & Hackathon',
      event2Meta: 'Innovation Hub · 9:00 AM',
      event2Body: 'Workshops, demos, and team sprint with alumni judges.',
      event3Date: 'DEC 12',
      event3Title: 'Dinner & Awards Night',
      event3Meta: 'Banquet Hall · 6:00 PM',
      event3Body: 'Black-tie celebration honoring excellence and graduating seniors.',
      event4Date: '',
      event4Title: '',
      event4Meta: '',
      event4Body: '',
      backgroundColor: '#FFFFFF',
      textColor: '#0C1F16',
      accentColor: '#D4A017',
    },
    fields: [
      { key: 'eyebrow', label: 'Section eyebrow', kind: 'text' },
      { key: 'title', label: 'Section heading', kind: 'text' },
      { key: 'subtitle', label: 'Section subtitle', kind: 'textarea' },
      { key: 'event1Date', label: 'Event 1 date badge', kind: 'text' },
      { key: 'event1Title', label: 'Event 1 title', kind: 'text' },
      { key: 'event1Meta', label: 'Event 1 venue & time', kind: 'text' },
      { key: 'event1Body', label: 'Event 1 description', kind: 'textarea' },
      { key: 'event2Date', label: 'Event 2 date badge', kind: 'text' },
      { key: 'event2Title', label: 'Event 2 title', kind: 'text' },
      { key: 'event2Meta', label: 'Event 2 venue & time', kind: 'text' },
      { key: 'event2Body', label: 'Event 2 description', kind: 'textarea' },
      { key: 'event3Date', label: 'Event 3 date badge', kind: 'text' },
      { key: 'event3Title', label: 'Event 3 title', kind: 'text' },
      { key: 'event3Meta', label: 'Event 3 venue & time', kind: 'text' },
      { key: 'event3Body', label: 'Event 3 description', kind: 'textarea' },
      { key: 'event4Date', label: 'Event 4 date badge (optional)', kind: 'text' },
      { key: 'event4Title', label: 'Event 4 title', kind: 'text' },
      { key: 'event4Meta', label: 'Event 4 venue & time', kind: 'text' },
      { key: 'event4Body', label: 'Event 4 description', kind: 'textarea' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'TeamBlock',
    label: 'Leadership & Executives',
    category: 'Signature',
    description: 'Showcase up to 4 officers, executives, or faculty leaders.',
    defaultProps: {
      eyebrow: 'Leadership',
      title: 'Executive Council',
      subtitle: 'Meet the officers coordinating academics, socials, and treasury.',
      member1Name: 'Head of Department',
      member1Role: 'Faculty Administration',
      member1Bio: 'Academic standards, research mentorship, and institutional oversight.',
      member1ImageUrl: '',
      member2Name: 'Association President',
      member2Role: 'Student Executive',
      member2Bio: 'Representing students and leading departmental initiatives.',
      member2ImageUrl: '',
      member3Name: 'Director of Socials',
      member3Role: 'Events & Culture',
      member3Bio: 'Curating flagship socials, dinner night, sports, and student culture.',
      member3ImageUrl: '',
      member4Name: 'Financial Secretary',
      member4Role: 'Treasury & Receipts',
      member4Bio: 'Managing dues records, transparent reporting, and teller verification.',
      member4ImageUrl: '',
      backgroundColor: '#F7FAF8',
      textColor: '#0C1F16',
      accentColor: '#0B4F32',
    },
    fields: [
      { key: 'eyebrow', label: 'Section eyebrow', kind: 'text' },
      { key: 'title', label: 'Section heading', kind: 'text' },
      { key: 'subtitle', label: 'Section subtitle', kind: 'textarea' },
      { key: 'member1Name', label: 'Person 1 name', kind: 'text' },
      { key: 'member1Role', label: 'Person 1 role', kind: 'text' },
      { key: 'member1Bio', label: 'Person 1 bio', kind: 'textarea' },
      { key: 'member1ImageUrl', label: 'Person 1 photo URL (optional)', kind: 'url' },
      { key: 'member2Name', label: 'Person 2 name', kind: 'text' },
      { key: 'member2Role', label: 'Person 2 role', kind: 'text' },
      { key: 'member2Bio', label: 'Person 2 bio', kind: 'textarea' },
      { key: 'member2ImageUrl', label: 'Person 2 photo URL (optional)', kind: 'url' },
      { key: 'member3Name', label: 'Person 3 name', kind: 'text' },
      { key: 'member3Role', label: 'Person 3 role', kind: 'text' },
      { key: 'member3Bio', label: 'Person 3 bio', kind: 'textarea' },
      { key: 'member3ImageUrl', label: 'Person 3 photo URL (optional)', kind: 'url' },
      { key: 'member4Name', label: 'Person 4 name (optional)', kind: 'text' },
      { key: 'member4Role', label: 'Person 4 role', kind: 'text' },
      { key: 'member4Bio', label: 'Person 4 bio', kind: 'textarea' },
      { key: 'member4ImageUrl', label: 'Person 4 photo URL (optional)', kind: 'url' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'FaqBlock',
    label: 'FAQ Accordion',
    category: 'Signature',
    description: 'Expandable answers for payments, receipts, and clearance.',
    defaultProps: {
      eyebrow: 'Help Desk',
      title: 'Frequently asked questions',
      subtitle: 'Quick answers before you pay.',
      faq1Question: 'How do I get my receipt after payment?',
      faq1Answer: 'Veil issues an official numbered PDF receipt immediately after bank transfer confirmation.',
      faq2Question: 'Can I pay through WhatsApp?',
      faq2Answer: 'Yes — copy the WhatsApp command from any collection page and send it to Veil on WhatsApp.',
      faq3Question: 'What if I paid before this site launched?',
      faq3Answer: 'Use the Historical Teller tab on eligible collections to upload your slip for executive review.',
      faq4Question: '',
      faq4Answer: '',
      backgroundColor: '#FFFFFF',
      textColor: '#0C1F16',
      accentColor: '#0B4F32',
    },
    fields: [
      { key: 'eyebrow', label: 'Section eyebrow', kind: 'text' },
      { key: 'title', label: 'Section heading', kind: 'text' },
      { key: 'subtitle', label: 'Section subtitle', kind: 'textarea' },
      { key: 'faq1Question', label: 'Question 1', kind: 'text' },
      { key: 'faq1Answer', label: 'Answer 1', kind: 'textarea' },
      { key: 'faq2Question', label: 'Question 2', kind: 'text' },
      { key: 'faq2Answer', label: 'Answer 2', kind: 'textarea' },
      { key: 'faq3Question', label: 'Question 3', kind: 'text' },
      { key: 'faq3Answer', label: 'Answer 3', kind: 'textarea' },
      { key: 'faq4Question', label: 'Question 4 (optional)', kind: 'text' },
      { key: 'faq4Answer', label: 'Answer 4', kind: 'textarea' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'ContactBanner',
    label: 'Contact & CTA Band',
    category: 'Signature',
    description: 'Closing contact strip with location, office hours, email, and primary CTA.',
    defaultProps: {
      eyebrow: 'Secretariat & Inquiries',
      title: 'Need assistance with dues or events?',
      subtitle: 'Reach our team during office hours or jump straight to open collections.',
      email: 'info@organization.org',
      location: 'Main Campus Secretariat',
      hours: 'Mon – Fri · 9:00 AM – 4:00 PM',
      primaryCtaLabel: 'Open Collections',
      primaryCtaUrl: '#collections-heading',
      secondaryCtaLabel: '',
      secondaryCtaUrl: '',
      backgroundColor: '#07291A',
      textColor: '#F8FAF8',
      accentColor: '#D4A017',
    },
    fields: [
      { key: 'eyebrow', label: 'Eyebrow', kind: 'text' },
      { key: 'title', label: 'Heading', kind: 'text' },
      { key: 'subtitle', label: 'Subtitle', kind: 'textarea' },
      { key: 'email', label: 'Contact email', kind: 'text' },
      { key: 'location', label: 'Location / address', kind: 'text' },
      { key: 'hours', label: 'Office hours', kind: 'text' },
      { key: 'primaryCtaLabel', label: 'Primary CTA label', kind: 'text' },
      { key: 'primaryCtaUrl', label: 'Primary CTA URL', kind: 'url', placeholder: '#collections-heading' },
      { key: 'secondaryCtaLabel', label: 'Secondary CTA label', kind: 'text' },
      { key: 'secondaryCtaUrl', label: 'Secondary CTA URL', kind: 'url' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'ColumnsBlock',
    label: 'Two Columns',
    category: 'Content',
    description: 'Balanced two-column feature or policy spotlight.',
    defaultProps: {
      eyebrow: 'Details',
      leftTitle: 'First highlight',
      leftBody: 'Describe a program, benefit, or important detail for visitors.',
      rightTitle: 'Second highlight',
      rightBody: 'Add complementary context or instructions.',
      backgroundColor: '#F7FAF8',
      textColor: '#0C1F16',
      accentColor: '#0B4F32',
    },
    fields: [
      { key: 'eyebrow', label: 'Eyebrow (optional)', kind: 'text' },
      { key: 'leftTitle', label: 'Left heading', kind: 'text' },
      { key: 'leftBody', label: 'Left text', kind: 'textarea' },
      { key: 'rightTitle', label: 'Right heading', kind: 'text' },
      { key: 'rightBody', label: 'Right text', kind: 'textarea' },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
      { key: 'accentColor', label: 'Accent color', kind: 'color' },
    ],
  },
  {
    type: 'TextBlock',
    label: 'Editorial Statement',
    category: 'Content',
    description: 'Focused narrative or official notice block.',
    defaultProps: {
      eyebrow: 'About Us',
      title: 'A message from our leadership',
      body: 'Share your mission, upcoming goals, or important announcements with clarity.',
      backgroundColor: '#FFFFFF',
      textColor: '#0C1F16',
      alignment: 'left',
      spacing: 'comfortable',
      textSize: 'medium',
    },
    fields: [
      { key: 'eyebrow', label: 'Eyebrow (optional)', kind: 'text' },
      { key: 'title', label: 'Heading', kind: 'text' },
      { key: 'body', label: 'Body copy', kind: 'textarea' },
      {
        key: 'alignment',
        label: 'Alignment',
        kind: 'select',
        options: [
          { label: 'Left', value: 'left' },
          { label: 'Center', value: 'center' },
          { label: 'Right', value: 'right' },
        ],
      },
      {
        key: 'textSize',
        label: 'Text size',
        kind: 'select',
        options: [
          { label: 'Small', value: 'small' },
          { label: 'Medium', value: 'medium' },
          { label: 'Large', value: 'large' },
        ],
      },
      {
        key: 'spacing',
        label: 'Spacing',
        kind: 'select',
        options: [
          { label: 'Compact', value: 'compact' },
          { label: 'Comfortable', value: 'comfortable' },
          { label: 'Spacious', value: 'spacious' },
        ],
      },
      { key: 'backgroundColor', label: 'Background', kind: 'color' },
      { key: 'textColor', label: 'Text color', kind: 'color' },
    ],
  },
  {
    type: 'ImageBlock',
    label: 'Media Frame',
    category: 'Content',
    description: 'Framed image or campus banner with optional caption.',
    defaultProps: {
      imageUrl: '',
      alt: 'Featured photograph',
      caption: '',
      width: 'large',
    },
    fields: [
      { key: 'imageUrl', label: 'Image URL', kind: 'url', placeholder: 'https://...' },
      { key: 'alt', label: 'Alt text', kind: 'text' },
      { key: 'caption', label: 'Caption (optional)', kind: 'text' },
      {
        key: 'width',
        label: 'Frame width',
        kind: 'select',
        options: [
          { label: 'Small', value: 'small' },
          { label: 'Medium', value: 'medium' },
          { label: 'Large', value: 'large' },
        ],
      },
    ],
  },
  {
    type: 'ButtonBlock',
    label: 'Action Button',
    category: 'Layout',
    description: 'Standalone call-to-action button linking to collections or an external URL.',
    defaultProps: {
      label: 'View Open Collections',
      url: '#collections-heading',
      backgroundColor: '#0B4F32',
      textColor: '#FFFFFF',
      alignment: 'center',
    },
    fields: [
      { key: 'label', label: 'Button label', kind: 'text' },
      { key: 'url', label: 'Link URL', kind: 'url', placeholder: '#collections-heading' },
      {
        key: 'alignment',
        label: 'Alignment',
        kind: 'select',
        options: [
          { label: 'Left', value: 'left' },
          { label: 'Center', value: 'center' },
          { label: 'Right', value: 'right' },
        ],
      },
      { key: 'backgroundColor', label: 'Button background', kind: 'color' },
      { key: 'textColor', label: 'Button text', kind: 'color' },
    ],
  },
  {
    type: 'SpacerBlock',
    label: 'Spacer',
    category: 'Layout',
    description: 'Clean breathing room between sections.',
    defaultProps: {
      size: 'comfortable',
    },
    fields: [
      {
        key: 'size',
        label: 'Height',
        kind: 'select',
        options: [
          { label: 'Compact', value: 'compact' },
          { label: 'Comfortable', value: 'comfortable' },
          { label: 'Spacious', value: 'spacious' },
        ],
      },
    ],
  },
]

export const SECTION_DEFINITION_MAP = new Map<string, SectionDefinition>(
  SECTION_CATALOG.map((def) => [def.type, def]),
)

export function createSection(type: SiteComponentType, rootProps?: SiteRootProps): SiteSection {
  const def = SECTION_DEFINITION_MAP.get(type)
  const base = { ...(def?.defaultProps ?? {}) }
  const id = `${type.toLowerCase()}-${Math.random().toString(36).slice(2, 8)}`
  if (rootProps) {
    const primary = safeColor(rootProps.primaryColor, '#0B4F32')
    const accent = safeColor(rootProps.accentColor, '#D4A017')
    const bg = safeColor(rootProps.backgroundColor, '#F7FAF8')
    const surface = safeColor(rootProps.surfaceColor, '#FFFFFF')
    const text = safeColor(rootProps.textColor, '#0C1F16')
    if (type === 'Hero' || type === 'ContactBanner') {
      base.backgroundColor = primary
      base.textColor = isLightColor(primary) ? '#0F172A' : '#F8FAF8'
      base.accentColor = accent
    } else if (type === 'ButtonBlock') {
      base.backgroundColor = primary
      base.textColor = isLightColor(primary) ? '#0F172A' : '#FFFFFF'
    } else if ('backgroundColor' in base) {
      base.backgroundColor = type === 'StatsStrip' || type === 'FaqBlock' ? surface : bg
      if ('textColor' in base) base.textColor = text
      if ('accentColor' in base) base.accentColor = primary
    }
  }
  return { type, props: { id, ...base } }
}

export function applyPaletteToPageData(data: SitePageData, palette: BrandPalette): SitePageData {
  const nextRoot: SiteRootProps = {
    ...(data.root?.props ?? {}),
    backgroundColor: palette.backgroundColor,
    surfaceColor: palette.surfaceColor,
    textColor: palette.textColor,
    primaryColor: palette.primaryColor,
    accentColor: palette.accentColor,
  }
  const nextContent = (data.content ?? []).map((section, index) => {
    const props = { ...(section.props ?? {}) }
    if (section.type === 'Hero') {
      props.backgroundColor = palette.primaryColor
      props.textColor = isLightColor(palette.primaryColor) ? palette.textColor : '#F8FAF8'
      props.accentColor = palette.accentColor
    } else if (section.type === 'ContactBanner') {
      props.backgroundColor = palette.darkBandBg
      props.textColor = palette.darkBandText
      props.accentColor = palette.accentColor
    } else if (section.type === 'ButtonBlock') {
      props.backgroundColor = palette.primaryColor
      props.textColor = isLightColor(palette.primaryColor) ? palette.textColor : '#FFFFFF'
    } else {
      if ('backgroundColor' in props) {
        props.backgroundColor = index % 2 === 1 ? palette.surfaceColor : palette.backgroundColor
      }
      if ('textColor' in props) {
        props.textColor = palette.textColor
      }
      if ('accentColor' in props) {
        props.accentColor =
          section.type === 'ScheduleBlock' ? palette.accentColor : palette.primaryColor
      }
    }
    return { ...section, props }
  })
  return {
    ...data,
    root: { ...(data.root ?? {}), props: nextRoot },
    content: nextContent,
  }
}

export const starterSiteData: SitePageData = {
  root: {
    props: {
      logoUrl: '',
      brandName: '',
      brandTagline: 'Official Portal',
      backgroundColor: '#F7FAF8',
      surfaceColor: '#FFFFFF',
      textColor: '#0C1F16',
      primaryColor: '#0B4F32',
      accentColor: '#D4A017',
      fontFamily: 'editorial',
      pageWidth: 'wide',
      buttonRadius: 'rounded',
      headerStyle: 'glass',
      announcementText: '',
      announcementHref: '#collections-heading',
      navCtaLabel: 'View collections',
      navCtaUrl: '#collections-heading',
    },
  },
  content: [createSection('Hero'), createSection('FeatureGrid')],
}
