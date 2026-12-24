import { useState } from "react";

import { call, problemText, type Schemas } from "@/lib/api";
import { showTime } from "@/lib/dates";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Input, Notice, Screen, SignInNeeded, T, Wrap } from "@/ui";

type Ticket = Schemas["TicketOut"];
const TOPICS: { key: Schemas["TicketIn"]["category"]; en: string; pt: string; fr: string }[] = [
  { key: "general", en: "A question", pt: "Uma pergunta", fr: "Une question" },
  { key: "booking_dispute", en: "A booking", pt: "Uma reserva", fr: "Une réservation" },
  { key: "payment_dispute", en: "A payment", pt: "Um pagamento", fr: "Un paiement" },
  { key: "refund_request", en: "A refund", pt: "Um reembolso", fr: "Un remboursement" },
  { key: "property_complaint", en: "A property's conduct", pt: "A conduta de um alojamento", fr: "La conduite d'un établissement" },
  { key: "complaint", en: "A complaint", pt: "Uma reclamação", fr: "Une réclamation" },
];

/** Chat with the Diyneco team. An open conversation looks for new answers every few seconds. */
export default function Help() {
  const { customer, t, w, locale } = useSession();
  const list = useApi<Schemas["TicketList"]>(customer ? "/customer/tickets" : null, 30_000);
  const [open, setOpen] = useState<string | null>(null);
  const [topic, setTopic] = useState(TOPICS[0]!.key);
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  if (!customer) return <Screen><T>{w.support_text}</T><SignInNeeded next="/help" /></Screen>;
  if (open) return <Chat id={open} onClose={() => { setOpen(null); void list.reload(); }} />;
  const send = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const made = await call<Ticket>("POST", "/customer/tickets", { category: topic, subject: subject.trim(), message: message.trim(), booking_reference: null });
      setSubject("");
      setMessage("");
      setOpen(made.id);
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Screen onRefresh={list.reload}>
      <T kind="title">{w.support}</T>
      <T kind="muted">{w.support_text}</T>
      {list.data?.data.map((x) => (
        <Card key={x.id} label={x.subject} onPress={() => setOpen(x.id)}>
          <T kind="strong">{x.subject}</T>
          <T kind="small">{x.number} · {x.status.replace(/_/g, " ")} · {showTime(x.updated_at, locale)}</T>
        </Card>
      ))}
      <Card>
        <T kind="strong">{w.topic}</T>
        <Wrap>{TOPICS.map((x) => <Chip key={x.key} title={x[locale]} on={topic === x.key} onPress={() => setTopic(x.key)} />)}</Wrap>
        <Input label={w.subject} value={subject} onChangeText={setSubject} maxLength={160} />
        <Input label={w.message} value={message} onChangeText={setMessage} maxLength={5000} multiline />
        <Notice text={problem ?? list.problem} />
        <Button title={w.send} busy={busy} disabled={subject.trim().length < 3 || !message.trim()} onPress={send} />
      </Card>
      <T kind="small">{t.privacy_note}</T>
    </Screen>
  );
}

function Chat({ id, onClose }: { id: string; onClose: () => void }) {
  const { w, locale } = useSession();
  const { data: ticket, problem, setData } = useApi<Ticket>(`/customer/tickets/${id}`, 5_000);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const send = async () => {
    setBusy(true);
    setFailed(null);
    try {
      setData(await call<Ticket>("POST", `/customer/tickets/${id}/messages`, { message: reply.trim() }));
      setReply("");
    } catch (e) {
      setFailed(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Screen
      footer={
        <>
          <Input label={w.message} value={reply} onChangeText={setReply} maxLength={5000} multiline />
          <Button title={w.send} busy={busy} disabled={!reply.trim()} onPress={send} />
        </>
      }
    >
      <Button tone="plain" title={w.support} icon="chevron-back" onPress={onClose} />
      <T kind="heading">{ticket ? `${ticket.number} · ${ticket.subject}` : ""}</T>
      <Notice text={failed ?? problem} />
      {ticket?.messages?.map((m, i) => (
        <Card key={i}>
          <T kind="small">{m.author_kind === "staff" ? `Diyneco · ${m.author_name}` : m.author_name} · {showTime(m.at, locale)}</T>
          <T selectable>{m.body}</T>
        </Card>
      ))}
    </Screen>
  );
}
