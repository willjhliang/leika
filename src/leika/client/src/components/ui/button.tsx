import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center rounded-md border border-transparent bg-clip-padding text-sm font-medium whitespace-nowrap transition-all outline-none select-none focus-visible:border-ring active:not-aria-[haspopup]:translate-y-px disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/80",
        // Leika: the outlined role is a raised card, the way a push button
        // sits proud of the window in Rex and macOS. The hairline is part of
        // the shadow, so the border stays transparent and the fill runs under
        // it. Pressing or opening it steps the fill toward the foreground.
        outline:
          "bg-card bg-clip-border shadow-(--leika-shadow-raised) hover:bg-[color-mix(in_oklch,var(--card),var(--foreground)_4%)] hover:text-foreground aria-expanded:bg-[color-mix(in_oklch,var(--card),var(--foreground)_4%)] aria-expanded:text-foreground [&_[data-icon]]:text-muted-foreground hover:[&_[data-icon]]:text-foreground",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_5%)] aria-expanded:bg-secondary aria-expanded:text-secondary-foreground",
        ghost:
          "hover:bg-muted hover:text-foreground aria-expanded:bg-muted aria-expanded:text-foreground dark:hover:bg-muted/50 [&_[data-icon]]:text-muted-foreground hover:[&_[data-icon]]:text-foreground",
        destructive:
          "bg-destructive/10 text-destructive hover:bg-destructive/20 focus-visible:border-destructive/40 dark:bg-destructive/20 dark:hover:bg-destructive/30",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        default:
          "h-8 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        xs: "h-6 gap-1 rounded-[min(var(--radius-md),10px)] px-2 text-xs in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3",
        sm: "h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.8rem] in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-9 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        icon: "size-8",
        "icon-xs":
          "size-6 rounded-[min(var(--radius-md),10px)] in-data-[slot=button-group]:rounded-lg [&_svg:not([class*='size-'])]:size-3",
        "icon-sm":
          "size-7 rounded-[min(var(--radius-md),12px)] in-data-[slot=button-group]:rounded-lg",
        "icon-lg": "size-9",
      },
    },
    // Leika: on the bare variants, an icon rests a step back from the words
    // beside it and comes up to full strength on hover, with the background
    // the variant already brings. Two shapes of the same rule, because a
    // button can be an icon or merely carry one:
    //
    // - The whole button, when the icon is all there is (an icon size). Every
    //   close, collapse, expand and send button in the app is one of these,
    //   and each was pasting -- or forgetting -- the same pair of classes.
    // - The icon alone, when it sits before a label (`data-icon`, which the
    //   sizes above already reach for to tighten the padding). The label
    //   stays where it was; it is what the button is called.
    //
    // The step is the muted foreground, which is what the rest of the app's
    // secondary text is -- so it only applies where that color reads as a
    // quieter version of the text beside it. On a fill it would not: over the
    // accent a neutral gray is a different color at worse contrast, not a
    // softer one. Filled variants leave the icon on the same foreground as
    // their label.
    compoundVariants: [
      {
        variant: ["ghost", "outline"],
        size: ["icon", "icon-xs", "icon-sm", "icon-lg"],
        class: "text-muted-foreground hover:text-foreground",
      },
    ],
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}

export { Button, buttonVariants };
