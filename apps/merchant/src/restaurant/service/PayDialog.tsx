"use client";

import { type components, formatMoney, ok, toAmountInput } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Field, Input } from "@diyneco/shared-ui";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import { AmountField, type Check, minor } from "../shared";
import { billName } from "./Bills";

type Method = components["schemas"]["CheckPaymentIn"]["method"];
const METHODS: [Method, string][] = [
  ["card_terminal", "Card"],
  ["cash", "Cash"],
  ["room_charge", "Room"],
];

/** Payment for a bill, or for part of it when guests split. Card details are never entered here:
 * only the reference printed on the terminal's slip. */
export function PayDialog({ check, onClose }: { check: Check; onClose: () => void }) {
  const { api } = useSession();
  const cur = check.due.currency;
  const [method, setMethod] = useState<Method>("card_terminal");
  const [ways, setWays] = useState("1");
  const [amount, setAmount] = useState(toAmountInput(check.due));
  const [tip, setTip] = useState(check.tip_offer ? toAmountInput(check.tip_offer) : "");
  const [tendered, setTendered] = useState("");
  const [reference, setReference] = useState("");
  const [room, setRoom] = useState("");
  const [surname, setSurname] = useState("");
  const onRoom = method === "room_charge";
  const pay = useAction(
    () =>
      ok(
        api.POST("/api/v1/checks/{check_id}/payments", {
          params: { path: { check_id: check.id } },
          body: onRoom
            ? { method, room_number: room.trim(), surname: surname.trim() }
            : {
                method,
                amount: minor(amount, cur),
                tip: tip ? minor(tip, cur) : null,
                tendered: method === "cash" && tendered ? minor(tendered, cur) : null,
                terminal_reference: method === "card_terminal" ? reference.trim() : null,
              },
        }),
      ),
    {
      success: (c) => {
        const change = c.payments.at(-1)?.change;
        return `${c.status === "paid" ? "Bill paid." : `${formatMoney(c.due)} still owed.`}${change?.amount_minor ? ` Change: ${formatMoney(change)}.` : ""}`;
      },
      onDone: onClose,
    },
  );
  const bad = onRoom
    ? !room.trim() || !surname.trim()
    : !minor(amount, cur)?.amount_minor || (tip !== "" && !minor(tip, cur)) || (tendered !== "" && !minor(tendered, cur)) || (method === "card_terminal" && !/^[A-Za-z0-9-]{4,20}$/.test(reference.trim()));
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Pay ${billName(check).toLowerCase()}`}
      description={`${formatMoney(check.due)} is owed on bill #${check.number}${check.service.amount_minor ? `, ${check.service_bp / 100}% service included` : ""}.`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Back</Button>
          <Button disabled={bad || pay.isPending} onClick={() => pay.mutate(undefined)}>Record payment</Button>
        </>
      }
    >
      <div className="grid gap-4">
        <div className="flex gap-2" role="group" aria-label="Payment method">
          {METHODS.map(([m, text]) => (
            <Button key={m} variant={m === method ? "primary" : "secondary"} aria-pressed={m === method} onClick={() => setMethod(m)}>{text}</Button>
          ))}
        </div>
        {onRoom ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Room number">{(p) => <Input {...p} autoFocus maxLength={20} value={room} onChange={(e) => setRoom(e.target.value)} />}</Field>
            <Field label="Guest's surname">{(p) => <Input {...p} maxLength={120} value={surname} onChange={(e) => setSurname(e.target.value)} />}</Field>
            <p className="col-span-full text-sm text-muted">The whole bill goes on the guest&apos;s hotel bill. Both must match a checked-in guest.</p>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Split evenly between">
              {(p) => (
                <Input
                  {...p}
                  type="number"
                  min={1}
                  max={50}
                  value={ways}
                  onChange={(e) => {
                    setWays(e.target.value);
                    const n = Math.max(1, Number(e.target.value) || 1);
                    setAmount(toAmountInput({ amount_minor: Math.ceil(check.due.amount_minor / n), currency: cur }));
                  }}
                />
              )}
            </Field>
            <AmountField label="Amount" currency={cur} value={amount} onChange={setAmount} />
            <AmountField label={check.tip_offer ? "Tip the guest offered" : check.service_bp ? "Extra tip (service is included)" : "Tip"} currency={cur} value={tip} onChange={setTip} />
            {method === "cash" ? (
              <AmountField label="Cash given" currency={cur} value={tendered} onChange={setTendered} />
            ) : (
              <Field label="Slip reference" hint="Printed on the card machine's slip. Never a card number.">
                {(p) => <Input {...p} maxLength={20} value={reference} onChange={(e) => setReference(e.target.value)} />}
              </Field>
            )}
          </div>
        )}
        <ErrorNotice error={pay.error} />
      </div>
    </Dialog>
  );
}
