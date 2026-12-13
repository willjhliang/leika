import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";

import {
  FIELD_SURFACE,
  FOCUS_RING,
  RAISED_HOVER,
  RAISED_SURFACE,
} from "@/components/ui/surface";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  cn(
    "group/button inline-flex shrink-0 items-center justify-center rounded-lg border border-transparent text-sm font-medium whitespace-nowrap transition-[color,background-color,border-color,box-shadow,opacity,translate] select-none active:not-aria-[haspopup]:translate-y-px data-disabled:pointer-events-none data-disabled:opacity-50 aria-invalid:border-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
    FOCUS_RING,
  ),
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/80",
        // A button raised off its surface, as the shell's pills are.
        raised: cn(
          RAISED_SURFACE,
          RAISED_HOVER,
          "[&_[data-icon]]:text-muted-foreground hover:[&_[data-icon]]:text-foreground",
        ),
        // A button that opens a choice, worn as the field it fills in.
        field: cn(FIELD_SURFACE, "font-normal"),
        ghost:
          "hover:bg-(--leika-tint) hover:text-foreground aria-expanded:bg-(--leika-tint) aria-expanded:text-foreground [&_[data-icon]]:text-muted-foreground hover:[&_[data-icon]]:text-foreground",
      },
      size: {
        default:
          "h-8 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        xs: "h-6 gap-1 px-2 text-xs has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3",
        sm: "h-7 gap-1 px-2.5 text-[0.8rem] has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        "icon-xs":
          "size-6 rounded-full corner-round in-data-[slot=button-group]:rounded-lg [&_svg:not([class*='size-'])]:size-3",
        "icon-sm":
          "size-7 rounded-full corner-round in-data-[slot=button-group]:rounded-lg",
      },
    },
    // On bare variants an icon rests muted and comes up on hover; filled
    // variants keep it on their label's color.
    compoundVariants: [
      {
        variant: ["ghost", "raised"],
        size: ["icon-xs", "icon-sm"],
        class: "text-muted-foreground hover:text-foreground",
      },
    ],
    defaultVariants: { variant: "default", size: "default" },
  },
);

function Button({
  className,
  variant,
  size,
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}

export { Button, buttonVariants };
