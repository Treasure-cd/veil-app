import type { Config, Data } from '@puckeditor/core'
import { safeSiteLinkUrl } from '../../../lib/publicCollectionUx'

type Alignment = 'left' | 'center' | 'right'
type Spacing = 'compact' | 'comfortable' | 'spacious'
type TextScale = 'small' | 'medium' | 'large'

interface HeroProps {
  title: string
  subtitle: string
  imageUrl: string
  backgroundColor: string
  textColor: string
  alignment: Alignment
  spacing: Spacing
  headingSize: TextScale
}

interface TextBlockProps {
  title: string
  body: string
  textColor: string
  alignment: Alignment
  spacing: Spacing
  textSize: TextScale
}

interface ImageBlockProps {
  imageUrl: string
  alt: string
  caption: string
  width: 'small' | 'medium' | 'large'
}

interface ButtonBlockProps {
  label: string
  url: string
  backgroundColor: string
  textColor: string
  alignment: Alignment
}

interface ColumnsBlockProps {
  leftTitle: string
  leftBody: string
  rightTitle: string
  rightBody: string
  backgroundColor: string
  textColor: string
}

interface SpacerBlockProps {
  size: Spacing
}

interface SiteRootProps {
  logoUrl: string
  backgroundColor: string
  textColor: string
  fontFamily: 'sans' | 'serif' | 'mono'
  pageWidth: 'narrow' | 'standard' | 'wide'
}

type SiteComponents = {
  Hero: HeroProps
  TextBlock: TextBlockProps
  ImageBlock: ImageBlockProps
  ButtonBlock: ButtonBlockProps
  ColumnsBlock: ColumnsBlockProps
  SpacerBlock: SpacerBlockProps
}

export type SitePageData = Data<SiteComponents, SiteRootProps>

const spacing = {
  compact: '2rem',
  comfortable: '4rem',
  spacious: '7rem',
} satisfies Record<Spacing, string>

const alignments = {
  left: 'left',
  center: 'center',
  right: 'right',
} satisfies Record<Alignment, string>

const headingSizes = {
  small: 'text-3xl sm:text-5xl',
  medium: 'text-4xl sm:text-6xl',
  large: 'text-5xl sm:text-7xl',
} satisfies Record<TextScale, string>

const textSizes = {
  small: 'text-sm sm:text-base',
  medium: 'text-base sm:text-lg',
  large: 'text-lg sm:text-xl',
} satisfies Record<TextScale, string>

function color(value: unknown, fallback: string): string {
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

function safeWebUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

function Image({ imageUrl, alt }: { imageUrl: string; alt: string }) {
  const src = safeWebUrl(imageUrl)
  return src ? <img src={src} alt={alt} className="h-full w-full object-cover" /> : null
}

export const siteConfig: Config<SiteComponents, SiteRootProps> = {
  categories: {
    content: {
      title: 'Content',
      components: ['Hero', 'TextBlock', 'ImageBlock', 'ColumnsBlock'],
      defaultExpanded: true,
    },
    actions: {
      title: 'Actions',
      components: ['ButtonBlock', 'SpacerBlock'],
    },
  },
  root: {
    fields: {
      logoUrl: { type: 'text', label: 'Logo URL' },
      backgroundColor: { type: 'text', label: 'Page background' },
      textColor: { type: 'text', label: 'Default text color' },
      fontFamily: {
        type: 'select',
        label: 'Font style',
        options: [
          { label: 'Sans serif', value: 'sans' },
          { label: 'Serif', value: 'serif' },
          { label: 'Monospace', value: 'mono' },
        ],
      },
      pageWidth: {
        type: 'select',
        label: 'Page width',
        options: [
          { label: 'Narrow', value: 'narrow' },
          { label: 'Standard', value: 'standard' },
          { label: 'Wide', value: 'wide' },
        ],
      },
    },
    defaultProps: {
      logoUrl: '',
      backgroundColor: '#ffffff',
      textColor: '#202020',
      fontFamily: 'sans',
      pageWidth: 'standard',
    },
    render: ({ children, logoUrl, backgroundColor, textColor, fontFamily, pageWidth }) => (
      <main
        style={{
          backgroundColor: color(backgroundColor, '#ffffff'),
          color: color(textColor, '#202020'),
          fontFamily:
            fontFamily === 'serif'
              ? 'Georgia, serif'
              : fontFamily === 'mono'
                ? 'monospace'
                : 'system-ui, sans-serif',
        }}
        className="w-full"
      >
        <div
          className="mx-auto w-full px-5 sm:px-8"
          style={{
            maxWidth:
              pageWidth === 'narrow'
                ? '48rem'
                : pageWidth === 'wide'
                  ? '90rem'
                  : '72rem',
          }}
        >
          {logoUrl && safeWebUrl(logoUrl) && (
            <div className="flex items-center py-6">
              <img src={safeWebUrl(logoUrl) ?? undefined} alt="Site logo" className="max-h-16 max-w-56 object-contain" />
            </div>
          )}
          {children}
        </div>
      </main>
    ),
  },
  components: {
    Hero: {
      label: 'Hero',
      fields: {
        title: { type: 'text', label: 'Heading' },
        subtitle: { type: 'textarea', label: 'Description' },
        imageUrl: { type: 'text', label: 'Image URL (optional)' },
        backgroundColor: { type: 'text', label: 'Background color' },
        textColor: { type: 'text', label: 'Text color' },
        alignment: {
          type: 'select',
          label: 'Text alignment',
          options: [
            { label: 'Left', value: 'left' },
            { label: 'Center', value: 'center' },
            { label: 'Right', value: 'right' },
          ],
        },
        spacing: {
          type: 'select',
          label: 'Section spacing',
          options: [
            { label: 'Compact', value: 'compact' },
            { label: 'Comfortable', value: 'comfortable' },
            { label: 'Spacious', value: 'spacious' },
          ],
        },
        headingSize: {
          type: 'select',
          label: 'Heading size',
          options: [
            { label: 'Small', value: 'small' },
            { label: 'Medium', value: 'medium' },
            { label: 'Large', value: 'large' },
          ],
        },
      },
      defaultProps: {
        title: 'A title that tells your story',
        subtitle: 'Share what you do and what makes it special.',
        imageUrl: '',
        backgroundColor: '#f4f1ed',
        textColor: '#202020',
        alignment: 'left',
        spacing: 'spacious',
        headingSize: 'medium',
      },
      render: ({
        title,
        subtitle,
        imageUrl,
        backgroundColor,
        textColor,
        alignment,
        spacing: sectionSpacing,
        headingSize,
      }: HeroProps) => (
        <section
          className="grid items-center gap-8 py-12 sm:py-16 md:grid-cols-2"
          style={{
            backgroundColor: color(backgroundColor, '#f4f1ed'),
            color: color(textColor, '#202020'),
            paddingBlock: spacing[sectionSpacing],
            textAlign: alignments[alignment] as Alignment,
          }}
        >
          <div className="px-6 sm:px-10">
            <h1 className={`${headingSizes[headingSize]} font-semibold leading-tight tracking-tight`}>
              {title}
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed opacity-75 sm:text-lg">
              {subtitle}
            </p>
          </div>
          {imageUrl && (
            <div className="mx-6 aspect-[4/3] overflow-hidden rounded-lg sm:mx-10">
              <Image imageUrl={imageUrl} alt={title} />
            </div>
          )}
        </section>
      ),
    },
    TextBlock: {
      label: 'Text',
      fields: {
        title: { type: 'text', label: 'Heading' },
        body: { type: 'textarea', label: 'Text' },
        textColor: { type: 'text', label: 'Text color' },
        alignment: {
          type: 'select',
          label: 'Text alignment',
          options: [
            { label: 'Left', value: 'left' },
            { label: 'Center', value: 'center' },
            { label: 'Right', value: 'right' },
          ],
        },
        spacing: {
          type: 'select',
          label: 'Section spacing',
          options: [
            { label: 'Compact', value: 'compact' },
            { label: 'Comfortable', value: 'comfortable' },
            { label: 'Spacious', value: 'spacious' },
          ],
        },
        textSize: {
          type: 'select',
          label: 'Text size',
          options: [
            { label: 'Small', value: 'small' },
            { label: 'Medium', value: 'medium' },
            { label: 'Large', value: 'large' },
          ],
        },
      },
      defaultProps: {
        title: 'A little about us',
        body: 'Tell visitors about your work, your values, or what they can expect.',
        textColor: '#202020',
        alignment: 'left',
        spacing: 'comfortable',
        textSize: 'medium',
      },
      render: ({ title, body, textColor, alignment, spacing: sectionSpacing, textSize }: TextBlockProps) => (
        <section
          className="px-6 sm:px-10"
          style={{
            color: color(textColor, '#202020'),
            paddingBlock: spacing[sectionSpacing],
            textAlign: alignments[alignment] as Alignment,
          }}
        >
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h2>
          <p className={`mt-4 whitespace-pre-wrap leading-relaxed opacity-75 ${textSizes[textSize]}`}>{body}</p>
        </section>
      ),
    },
    ImageBlock: {
      label: 'Image',
      fields: {
        imageUrl: { type: 'text', label: 'Image URL' },
        alt: { type: 'text', label: 'Image description' },
        caption: { type: 'text', label: 'Caption' },
        width: {
          type: 'select',
          label: 'Image width',
          options: [
            { label: 'Small', value: 'small' },
            { label: 'Medium', value: 'medium' },
            { label: 'Large', value: 'large' },
          ],
        },
      },
      defaultProps: {
        imageUrl: '',
        alt: 'Page image',
        caption: '',
        width: 'large',
      },
      render: ({ imageUrl, alt, caption, width }: ImageBlockProps) => {
        const src = safeWebUrl(imageUrl)
        if (!src) return <></>
        return (
          <figure
            className="mx-auto px-6 py-6 sm:px-10"
            style={{
              maxWidth: width === 'small' ? '32rem' : width === 'medium' ? '48rem' : '100%',
            }}
          >
            <div className="overflow-hidden rounded-lg">
              <Image imageUrl={src} alt={alt} />
            </div>
            {caption && !/in the editor/i.test(caption) && <figcaption className="mt-3 text-center text-sm opacity-60">{caption}</figcaption>}
          </figure>
        )
      },
    },
    ButtonBlock: {
      label: 'Button',
      fields: {
        label: { type: 'text', label: 'Button label' },
        url: { type: 'text', label: 'Link URL' },
        backgroundColor: { type: 'text', label: 'Button color' },
        textColor: { type: 'text', label: 'Text color' },
        alignment: {
          type: 'select',
          label: 'Alignment',
          options: [
            { label: 'Left', value: 'left' },
            { label: 'Center', value: 'center' },
            { label: 'Right', value: 'right' },
          ],
        },
      },
      defaultProps: {
        label: 'Get in touch',
        url: '',
        backgroundColor: '#202020',
        textColor: '#ffffff',
        alignment: 'left',
      },
      render: ({ label, url, backgroundColor, textColor, alignment }: ButtonBlockProps) => {
        const link = safeSiteLinkUrl(url)
        const buttonClass =
          'inline-flex min-h-12 items-center justify-center rounded px-6 py-3 text-sm font-medium transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900'
        const buttonStyle = {
          backgroundColor: color(backgroundColor, '#202020'),
          color: color(textColor, '#ffffff'),
        }
        return (
          <div className="px-6 py-4 sm:px-10" style={{ textAlign: alignments[alignment] as Alignment }}>
            {link ? (
              <a
                href={link.href}
                target={link.external ? '_blank' : undefined}
                rel={link.external ? 'noopener noreferrer' : undefined}
                className={buttonClass}
                style={buttonStyle}
              >
                {label}
              </a>
            ) : (
              <span className={buttonClass} style={buttonStyle}>
                {label}
              </span>
            )}
          </div>
        )
      },
    },
    ColumnsBlock: {
      label: 'Two columns',
      fields: {
        leftTitle: { type: 'text', label: 'Left heading' },
        leftBody: { type: 'textarea', label: 'Left text' },
        rightTitle: { type: 'text', label: 'Right heading' },
        rightBody: { type: 'textarea', label: 'Right text' },
        backgroundColor: { type: 'text', label: 'Background color' },
        textColor: { type: 'text', label: 'Text color' },
      },
      defaultProps: {
        leftTitle: 'First detail',
        leftBody: 'Describe a feature, service, or idea.',
        rightTitle: 'Another detail',
        rightBody: 'Give visitors another reason to learn more.',
        backgroundColor: '#f4f1ed',
        textColor: '#202020',
      },
      render: ({
        leftTitle,
        leftBody,
        rightTitle,
        rightBody,
        backgroundColor,
        textColor,
      }: ColumnsBlockProps) => (
        <section
          className="grid gap-8 px-6 py-12 sm:grid-cols-2 sm:px-10 sm:py-16"
          style={{
            backgroundColor: color(backgroundColor, '#f4f1ed'),
            color: color(textColor, '#202020'),
          }}
        >
          {[{ title: leftTitle, body: leftBody }, { title: rightTitle, body: rightBody }].map(
            (column, index) => (
              <article key={index}>
                <h2 className="text-xl font-semibold">{column.title}</h2>
                <p className="mt-3 whitespace-pre-wrap leading-relaxed opacity-75">{column.body}</p>
              </article>
            ),
          )}
        </section>
      ),
    },
    SpacerBlock: {
      label: 'Spacer',
      fields: {
        size: {
          type: 'select',
          label: 'Height',
          options: [
            { label: 'Compact', value: 'compact' },
            { label: 'Comfortable', value: 'comfortable' },
            { label: 'Spacious', value: 'spacious' },
          ],
        },
      },
      defaultProps: { size: 'comfortable' },
      render: ({ size }: SpacerBlockProps) => <div aria-hidden="true" style={{ height: spacing[size] }} />,
    },
  },
}

export const starterSiteData: SitePageData = {
  root: {
    props: {
      logoUrl: '',
      backgroundColor: '#ffffff',
      textColor: '#202020',
      fontFamily: 'sans',
      pageWidth: 'standard',
    },
  },
  content: [
    {
      type: 'Hero',
      props: {
        id: 'hero-start',
        title: 'A title that tells your story',
        subtitle: 'Share what you do and what makes it special.',
        imageUrl: '',
        backgroundColor: '#f4f1ed',
        textColor: '#202020',
        alignment: 'left',
        spacing: 'spacious',
        headingSize: 'medium',
      },
    },
    {
      type: 'TextBlock',
      props: {
        id: 'about-start',
        title: 'A little about us',
        body: 'Tell visitors about your work, your values, or what they can expect.',
        textColor: '#202020',
        alignment: 'left',
        spacing: 'comfortable',
        textSize: 'medium',
      },
    },
  ],
}
