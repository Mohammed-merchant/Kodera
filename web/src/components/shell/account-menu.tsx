"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound, LogOut, Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { TwoStepDialog } from "@/components/shell/two-step";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import {
  Menu,
  MenuContent,
  MenuItem,
  MenuLabel,
  MenuRadioGroup,
  MenuRadioItem,
  MenuSeparator,
  MenuTrigger,
} from "@/components/ui/menu";
import { PasswordInput } from "@/components/ui/password-input";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { ROLE_LABEL, useSignOut, type Me } from "@/lib/auth";
import { initials } from "@/lib/format";
import { useTheme, type ThemeChoice } from "@/lib/theme";
import { passwordRule } from "@/lib/validation";

export function AccountMenu({ me }: { me: Me }) {
  const { choice, setChoice } = useTheme();
  const signOut = useSignOut();
  const [pwOpen, setPwOpen] = useState(false);
  const [twoStep, setTwoStep] = useState(false);
  const role = me.platform_role && !me.impersonating ? me.platform_role : me.role;
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <button
            type="button"
            aria-label={`Account: ${me.name || me.email}`}
            className="grid size-8 place-items-center rounded-full border border-border bg-surface-2 text-xs font-semibold text-ink-2 hover:border-border-strong"
          >
            {initials(me.name || me.email)}
          </button>
        </MenuTrigger>
        <MenuContent className="w-64">
          <div className="px-2 py-2">
            <div className="truncate text-base font-medium text-ink">{me.name || me.email}</div>
            <div className="truncate text-sm text-ink-3">{me.email}</div>
            <div className="mt-1 text-xs text-ink-3">{ROLE_LABEL[role] ?? role}</div>
          </div>
          <MenuSeparator />
          <MenuLabel>Theme</MenuLabel>
          <MenuRadioGroup value={choice} onValueChange={(v) => setChoice(v as ThemeChoice)}>
            <MenuRadioItem value="light"><Sun className="size-4 text-ink-3" aria-hidden />Light</MenuRadioItem>
            <MenuRadioItem value="dark"><Moon className="size-4 text-ink-3" aria-hidden />Dark</MenuRadioItem>
            <MenuRadioItem value="system"><Monitor className="size-4 text-ink-3" aria-hidden />Same as device</MenuRadioItem>
          </MenuRadioGroup>
          <MenuSeparator />
          <MenuItem onSelect={() => setPwOpen(true)}><KeyRound />Change password</MenuItem>
          <MenuItem onSelect={() => setTwoStep(true)}><ShieldCheck />Two-step sign-in: {me.two_factor ? "on" : "off"}</MenuItem>
          <MenuItem onSelect={() => signOut.mutate()}><LogOut />Sign out</MenuItem>
        </MenuContent>
      </Menu>
      <ChangePasswordDialog open={pwOpen} onOpenChange={setPwOpen} />
      <TwoStepDialog open={twoStep} onOpenChange={setTwoStep} on={!!me.two_factor} />
    </>
  );
}

const schema = z
  .object({ current: z.string().min(1, "Enter your current password."), next: passwordRule, confirm: z.string() })
  .refine((v) => v.next === v.confirm, { path: ["confirm"], message: "The passwords differ." });

export function ChangePasswordDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { current: "", next: "", confirm: "" } });
  const errors = form.formState.errors;
  const submit = form.handleSubmit(async (v) => {
    try {
      await unwrap(api.POST("/auth/password", { body: { current: v.current, new: v.next } }));
      toast.success("Password changed. Other browsers were signed out.");
      form.reset();
      onOpenChange(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === "wrong_password") form.setError("current", { message: e.message });
      else if (e instanceof ApiError && e.fields.new) form.setError("next", { message: e.fields.new });
      else form.setError("root", { message: e instanceof Error ? e.message : "Could not change it." });
    }
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) form.reset();
        onOpenChange(o);
      }}
      title="Change password"
      description="Every other browser where you are signed in will be signed out."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" type="submit" form="change-password" loading={form.formState.isSubmitting}>
            Change password
          </Button>
        </>
      }
    >
      <form id="change-password" noValidate onSubmit={submit} className="grid gap-4">
        {errors.root && <p role="alert" className="text-base text-err">{errors.root.message}</p>}
        <Field label="Current password" error={errors.current?.message}>
          <PasswordInput autoComplete="current-password" autoFocus {...form.register("current")} />
        </Field>
        <Field label="New password" help="At least 10 characters, mixing two kinds." error={errors.next?.message}>
          <PasswordInput autoComplete="new-password" {...form.register("next")} />
        </Field>
        <Field label="Repeat the new password" error={errors.confirm?.message}>
          <PasswordInput autoComplete="new-password" {...form.register("confirm")} />
        </Field>
      </form>
    </Dialog>
  );
}
