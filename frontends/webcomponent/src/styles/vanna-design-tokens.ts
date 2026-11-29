import { css } from 'lit';

// DataQuery Agent purple palette; legacy token names are retained.
export const vannaDesignTokens = css`
  :host {
    /* Purple brand palette */
    --vanna-navy: #30253f;
    --vanna-cream: #f3eff9;
    --vanna-teal: #6d4bd1;
    --vanna-orange: rgb(254, 93, 38);
    --vanna-magenta: rgb(191, 19, 99);

    /* Color Palette - Light mode (default) */
    --vanna-background-root: #ffffff;
    --vanna-background-default: #f3eff9;
    --vanna-background-higher: #f8f5fc;
    --vanna-background-highest: #e9e2f3;
    --vanna-background-subtle: #fbf9fe;
    --vanna-background-lower: #efebf5;

    --vanna-foreground-default: #30253f;
    --vanna-foreground-dimmer: #70627e;
    --vanna-foreground-dimmest: #7d6d8c;

    --vanna-accent-primary-default: #6d4bd1;
    --vanna-accent-primary-rgb: 109, 75, 209;
    --vanna-accent-primary-stronger: #5535ac;
    --vanna-accent-primary-strongest: #44298d;
    --vanna-accent-primary-subtle: rgba(109, 75, 209, 0.1);
    --vanna-accent-primary-hover: #6040bd;

    --vanna-accent-positive-default: #198768;
    --vanna-accent-positive-stronger: #12654d;
    --vanna-accent-positive-subtle: rgba(25, 135, 104, 0.1);

    --vanna-accent-negative-default: rgb(239, 68, 68);
    --vanna-accent-negative-stronger: rgb(220, 38, 38);
    --vanna-accent-negative-subtle: rgba(239, 68, 68, 0.1);

    --vanna-accent-warning-default: rgb(254, 93, 38);
    --vanna-accent-warning-stronger: rgb(254, 93, 38);
    --vanna-accent-warning-subtle: rgba(254, 93, 38, 0.1);

    /* Outline/Border colors */
    --vanna-outline-default: #e2d9ef;
    --vanna-outline-dimmer: #eae3f2;
    --vanna-outline-dimmest: #f3eef8;
    --vanna-outline-hover: #8b6bc6;

    /* Typography */
    --vanna-font-family-default: "Space Grotesk", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif;
    --vanna-font-family-serif: "Roboto Slab", ui-serif, Georgia, serif;
    --vanna-font-family-mono: "Space Mono", ui-monospace, SFMono-Regular, "SF Mono", Monaco, Inconsolata, "Roboto Mono", "Ubuntu Mono", monospace;

    /* Spacing scale */
    --vanna-space-0: 0px;
    --vanna-space-1: 4px;
    --vanna-space-2: 8px;
    --vanna-space-3: 12px;
    --vanna-space-4: 16px;
    --vanna-space-5: 20px;
    --vanna-space-6: 24px;
    --vanna-space-7: 28px;
    --vanna-space-8: 32px;
    --vanna-space-10: 40px;
    --vanna-space-12: 48px;
    --vanna-space-16: 64px;

    /* Border radius */
    --vanna-border-radius-sm: 6px;
    --vanna-border-radius-md: 10px;
    --vanna-border-radius-lg: 14px;
    --vanna-border-radius-xl: 20px;
    --vanna-border-radius-2xl: 24px;
    --vanna-border-radius-full: 9999px;

    /* Shadows - Preline-inspired */
    --vanna-shadow-xs: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
    --vanna-shadow-sm: 0 1px 3px 0 rgba(0, 0, 0, 0.1), 0 1px 2px -1px rgba(0, 0, 0, 0.1);
    --vanna-shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -2px rgba(0, 0, 0, 0.1);
    --vanna-shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -4px rgba(0, 0, 0, 0.1);
    --vanna-shadow-xl: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 8px 10px -6px rgba(0, 0, 0, 0.1);
    --vanna-shadow-2xl: 0 25px 50px -12px rgba(0, 0, 0, 0.25);

    /* Animation durations */
    --vanna-duration-75: 75ms;
    --vanna-duration-100: 100ms;
    --vanna-duration-150: 150ms;
    --vanna-duration-200: 200ms;
    --vanna-duration-300: 300ms;
    --vanna-duration-500: 500ms;
    --vanna-duration-700: 700ms;

    /* Z-index scale */
    --vanna-z-dropdown: 1000;
    --vanna-z-sticky: 1020;
    --vanna-z-fixed: 1030;
    --vanna-z-modal: 1040;
    --vanna-z-popover: 1050;
    --vanna-z-tooltip: 1060;

    /* Chat-specific tokens */
    --vanna-chat-bubble-radius: 18px;
    --vanna-chat-bubble-radius-sm: 12px;
    --vanna-chat-spacing: 16px;
    --vanna-chat-avatar-size: 40px;
  }

  /* Dark theme overrides */
  :host([theme="dark"]) {
    --vanna-background-root: #17121f;
    --vanna-background-default: #211a2c;
    --vanna-background-higher: #2a2137;
    --vanna-background-highest: #382d47;
    --vanna-background-subtle: #1d1727;
    --vanna-background-lower: #100c16;

    --vanna-foreground-default: #f5f0fa;
    --vanna-foreground-dimmer: #c4b8d0;
    --vanna-foreground-dimmest: #aa9bb8;

    --vanna-accent-primary-default: #8060c7;
    --vanna-accent-primary-rgb: 128, 96, 199;
    --vanna-accent-primary-stronger: #6746ae;
    --vanna-accent-primary-strongest: #50318b;
    --vanna-accent-primary-subtle: rgba(128, 96, 199, 0.2);
    --vanna-accent-primary-hover: #8d6bd5;

    --vanna-accent-positive-default: #55be9b;
    --vanna-accent-positive-stronger: #85d4b8;
    --vanna-accent-positive-subtle: rgba(85, 190, 155, 0.15);

    --vanna-accent-negative-default: rgb(248, 113, 113);
    --vanna-accent-negative-stronger: rgb(239, 68, 68);
    --vanna-accent-negative-subtle: rgba(248, 113, 113, 0.15);

    --vanna-accent-warning-default: rgb(254, 93, 38);
    --vanna-accent-warning-stronger: rgb(254, 93, 38);
    --vanna-accent-warning-subtle: rgba(254, 93, 38, 0.15);

    --vanna-outline-default: #493859;
    --vanna-outline-dimmer: #3b2e4a;
    --vanna-outline-dimmest: #2b2237;
    --vanna-outline-hover: #9c7ad9;

    --vanna-shadow-xs: 0 1px 2px 0 rgba(0, 0, 0, 0.6);
    --vanna-shadow-sm: 0 1px 3px 0 rgba(0, 0, 0, 0.5), 0 1px 2px -1px rgba(0, 0, 0, 0.5);
    --vanna-shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.4), 0 2px 4px -2px rgba(0, 0, 0, 0.4);
    --vanna-shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.4), 0 4px 6px -4px rgba(0, 0, 0, 0.4);
    --vanna-shadow-xl: 0 20px 25px -5px rgba(0, 0, 0, 0.3), 0 8px 10px -6px rgba(0, 0, 0, 0.3);
    --vanna-shadow-2xl: 0 25px 50px -12px rgba(0, 0, 0, 0.6);
  }
`;
