module.exports = Object.assign({
            theme: {
                extend: {
                    fontFamily: {
                        sans: ['Inter', 'Noto Sans TC', 'sans-serif'],
                        mono: ['JetBrains Mono', 'monospace'],
                    },
                    colors: {
                        finred: {
                            DEFAULT: '#DC2626',
                            hover: '#B91C1C',
                            light: '#FEF2F2',
                            border: '#FECACA',
                        },
                        slateui: {
                            bg: '#F8FAFC',
                            card: '#FFFFFF',
                            border: '#E2E8F0',
                            text: '#0F172A',
                            body: '#475569',
                            muted: '#64748B',
                            soft: '#94A3B8',
                        }
                    }
                }
            }
        }, {content:["template.html"]});