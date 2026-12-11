import { cn, slotted } from "@/lib/utils";
import { Label } from "@/components/ui/label";

const ORIENTATION_CLASS = {
  vertical: "flex-col *:w-full [&>.sr-only]:w-auto",
  horizontal:
    "flex-row items-center has-[>[data-slot=field-content]]:items-start *:data-[slot=field-label]:flex-auto has-[>[data-slot=field-content]]:[&>[role=checkbox],[role=radio]]:mt-px",
};

export function Field({
  className,
  orientation = "vertical",
  ...props
}: React.ComponentProps<"div"> & {
  orientation?: keyof typeof ORIENTATION_CLASS;
}) {
  return (
    <div
      role="group"
      data-slot="field"
      data-orientation={orientation}
      className={cn(
        "group/field flex w-full gap-2 data-[invalid=true]:text-destructive",
        ORIENTATION_CLASS[orientation],
        className,
      )}
      {...props}
    />
  );
}

export const FieldContent = slotted(
  "div",
  "field-content",
  "group/field-content flex flex-1 flex-col gap-0.5 leading-snug",
);

export const FieldLabel = slotted(
  Label,
  "field-label",
  "group/field-label peer/field-label flex w-fit gap-2 leading-snug group-data-[disabled=true]/field:opacity-50 has-data-checked:border-primary/30 has-data-checked:bg-primary/5 has-[>[data-slot=field]]:rounded-lg has-[>[data-slot=field]]:border *:data-[slot=field]:p-2.5 dark:has-data-checked:border-primary/20 dark:has-data-checked:bg-primary/10 has-[>[data-slot=field]]:w-full has-[>[data-slot=field]]:flex-col",
);
