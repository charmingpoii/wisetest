import { useState, useRef, useEffect } from 'react';
import {
  Input, Button, List, Card, Spin, Tag, Space, Avatar, Typography,
  Empty, Divider, Modal, theme,
} from 'antd';
import {
  SendOutlined, UserOutlined, RobotOutlined,
  PlusOutlined, MessageOutlined, DeleteOutlined,
} from '@ant-design/icons';
import { chat, getChatHistory, deleteChatHistory } from '@/api/rag';
import { useRagChatStore } from '@/stores/ragChatStore';
import ReactMarkdown from 'react-markdown';
import dayjs from 'dayjs';
import PageHeader from '@/components/PageHeader';
import EvaluationPanel from '@/components/EvaluationPanel';

const { Text } = Typography;

interface HistorySession {
  session_id: string;
  title: string;
  last_time: string;
  messages: { question: string; answer: string; sources?: any[]; created_at: string; chat_history_id?: number }[];
}

export default function RAGChat() {
  const store = useRagChatStore();
  const [loading, setLoading] = useState(false);
  const [sessions, setSessions] = useState<HistorySession[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const { token } = theme.useToken();

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [store.messages]);

  // Load history sessions on mount
  useEffect(() => {
    loadSessions();
  }, []);

  const loadSessions = async () => {
    setSessionsLoading(true);
    try {
      const res = await getChatHistory({ limit: 200 });
      const items = res || [];
      // Group by session_id
      const sessionMap = new Map<string, HistorySession>();
      items.forEach((item: any) => {
        const sid = item.session_id;
        if (!sessionMap.has(sid)) {
          sessionMap.set(sid, {
            session_id: sid,
            title: item.question?.slice(0, 30) || '新对话',
            last_time: item.created_at,
            messages: [],
          });
        }
        sessionMap.get(sid)!.messages.push({
          question: item.question,
          answer: item.answer,
          sources: item.sources,
          created_at: item.created_at,
          chat_history_id: item.chat_history_id || item.id,
        });
      });
      // Sort sessions by last_time desc
      const sorted = Array.from(sessionMap.values()).sort(
        (a, b) => new Date(b.last_time).getTime() - new Date(a.last_time).getTime()
      );
      setSessions(sorted);
    } catch {
      // ignore
    } finally {
      setSessionsLoading(false);
    }
  };

  const startNewChat = () => {
    store.clear();
    // Refresh sessions list to show the newly saved session
    loadSessions();
  };

  const loadSession = (sid: string) => {
    const s = sessions.find((x) => x.session_id === sid);
    if (!s) return;
    store.setSessionId(sid);
    const msgs: { id: string; role: 'user' | 'assistant'; content: string; sources?: any[]; chat_history_id?: number }[] = [];
    // messages are stored desc from API, reverse to show chronologically
    const sorted = [...s.messages].sort(
      (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
    );
    sorted.forEach((m, idx) => {
      msgs.push({
        id: `${sid}-q-${idx}`,
        role: 'user',
        content: m.question,
      });
      msgs.push({
        id: `${sid}-a-${idx}`,
        role: 'assistant',
        content: m.answer,
        sources: m.sources,
        chat_history_id: m.chat_history_id,
      });
    });
    store.setMessages(msgs);
  };

  const handleSend = async () => {
    if (!store.input.trim() || loading) return;
    const userMsg = {
      id: Date.now().toString(),
      role: 'user' as const,
      content: store.input.trim(),
    };
    store.setMessages([...store.messages, userMsg]);
    store.setInput('');
    setLoading(true);

    try {
      const res = await chat({ message: userMsg.content, session_id: store.sessionId });
      const newSid = res.session_id || store.sessionId;
      if (!store.sessionId && newSid) {
        store.setSessionId(newSid);
        // Refresh sessions list after new chat starts
        loadSessions();
      }
      const assistantMsg = {
        id: (Date.now() + 1).toString(),
        role: 'assistant' as const,
        content: res.answer,
        sources: res.sources || [],
        chat_history_id: res.chat_history_id,
      };
      store.setMessages([...store.messages, assistantMsg]);
    } catch (e: any) {
      const errMsg =
        e?.response?.data?.detail ||
        '抱歉，服务暂时不可用，请稍后再试。';
      store.setMessages([
        ...store.messages,
        {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          content: `⚠️ ${errMsg}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleDeleteSession = (sid: string, e: React.MouseEvent) => {
    e.stopPropagation();
    Modal.confirm({
      title: '确认删除',
      content: '删除后该对话记录将无法恢复，是否继续？',
      okText: '删除',
      okType: 'danger',
      cancelText: '取消',
      onOk: async () => {
        try {
          await deleteChatHistory(sid);
          // 如果删除的是当前会话，清空当前对话
          if (sid === store.sessionId) {
            store.clear();
          }
          // 刷新列表
          loadSessions();
        } catch {
          // ignore: interceptor already shows error message
        }
      },
    });
  };

  return (
    <div style={{ display: 'flex', gap: 16, height: 'calc(100vh - 200px)' }}>
      {/* Sidebar: Session List */}
      <Card
        style={{
          width: 260,
          flexShrink: 0,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
        bodyStyle={{ padding: 12, flex: 1, overflow: 'auto' }}
        title={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span>对话记录</span>
            <Button
              type="primary"
              size="small"
              icon={<PlusOutlined />}
              onClick={startNewChat}
            >
              新对话
            </Button>
          </div>
        }
      >
        {sessionsLoading ? (
          <Spin size="small" style={{ display: 'block', marginTop: 20 }} />
        ) : sessions.length === 0 ? (
          <Empty description="暂无对话记录" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        ) : (
          <List
            dataSource={sessions}
            renderItem={(s) => (
              <List.Item key={s.session_id}
                style={{
                  padding: '8px 12px',
                  cursor: 'pointer',
                  borderRadius: 6,
                  background: s.session_id === store.sessionId ? 'var(--huitest-info-light)' : 'transparent',
                }}
                onClick={() => loadSession(s.session_id)}
              >
                <div style={{ width: '100%' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <MessageOutlined style={{ color: token.colorPrimary }} />
                    <Text
                      ellipsis
                      style={{
                        flex: 1,
                        fontWeight: s.session_id === store.sessionId ? 600 : 400,
                      }}
                    >
                      {s.title}
                    </Text>
                    <Button
                      type="text"
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      style={{ opacity: 0.6 }}
                      onClick={(e) => handleDeleteSession(s.session_id, e)}
                    />
                  </div>
                  <Text type="secondary" style={{ fontSize: 12, marginLeft: 22 }}>
                    {dayjs(s.last_time).format('MM-DD HH:mm')}
                  </Text>
                </div>
              </List.Item>
            )}
          />
        )}
      </Card>

      {/* Main Chat Area */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        <PageHeader
          title="智能对话"
          subtitle={store.sessionId ? `会话 ID: ${store.sessionId.slice(0, 8)}...` : undefined}
        />

        <Card
          style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}
          bodyStyle={{ flex: 1, overflow: 'auto', padding: '16px 24px' }}
        >
          {store.messages.length === 0 && (
            <div style={{ textAlign: 'center', paddingTop: 60, color: token.colorTextSecondary }}>
              <RobotOutlined style={{ fontSize: 48, marginBottom: 16, color: token.colorPrimary }} />
              <p style={{ fontSize: 16, fontWeight: 500 }}>你好！我是智能测试助手</p>
              <p>你可以问我任何关于测试领域的问题</p>
              <Divider />
              <Text type="secondary">左侧可查看历史对话记录</Text>
            </div>
          )}

          <List
            dataSource={store.messages}
            renderItem={(msg) => (
              <List.Item key={msg.id} style={{ border: 'none', padding: '8px 0' }}>
                <div
                  style={{
                    display: 'flex',
                    flexDirection: msg.role === 'user' ? 'row-reverse' : 'row',
                    alignItems: 'flex-start',
                    width: '100%',
                    gap: 12,
                  }}
                >
                  <Avatar
                    icon={msg.role === 'user' ? <UserOutlined /> : <RobotOutlined />}
                    style={{
                      background: msg.role === 'user' ? token.colorPrimary : token.colorSuccess,
                      flexShrink: 0,
                    }}
                  />
                  <div
                    style={{
                      maxWidth: '80%',
                      background: msg.role === 'user' ? 'var(--huitest-info-light)' : 'var(--huitest-success-light)',
                      padding: '12px 16px',
                      borderRadius: msg.role === 'user' ? '12px 12px 0 12px' : '12px 12px 12px 0',
                      wordBreak: 'break-word',
                    }}
                  >
                    {msg.role === 'assistant' ? (
                      <div className="markdown-body">
                        <ReactMarkdown>{msg.content}</ReactMarkdown>
                      </div>
                    ) : (
                      <Text>{msg.content}</Text>
                    )}

                    {msg.sources && msg.sources.length > 0 && (
                      <div style={{ marginTop: 8 }}>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          参考来源:
                        </Text>
                        <Space size={[0, 4]} wrap style={{ marginTop: 4 }}>
                          {msg.sources.map((s: any, i: number) => (
                            <Tag key={i} color="blue">
                              {s.document_name || `文档${s.document_id}`}
                              {s.category_name && ` · ${s.category_name}`}
                            </Tag>
                          ))}
                        </Space>
                      </div>
                    )}
                    {msg.role === 'assistant' && msg.chat_history_id && (
                      <div style={{ marginTop: 10 }}>
                        <EvaluationPanel compact targetType="chat_history" targetKey={String(msg.chat_history_id)} title="回答评价" />
                      </div>
                    )}
                  </div>
                </div>
              </List.Item>
            )}
          />
          <div ref={messagesEndRef} />
          {loading && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 0' }}>
              <Avatar icon={<RobotOutlined />} style={{ background: token.colorSuccess }} />
              <Spin size="small" />
              <Text type="secondary">思考中...</Text>
            </div>
          )}
        </Card>

        <Card style={{ marginTop: 16, flexShrink: 0 }}>
          <Input.TextArea
            value={store.input}
            onChange={(e) => store.setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="输入问题，按 Enter 发送，Shift+Enter 换行"
            autoSize={{ minRows: 1, maxRows: 4 }}
            style={{ marginBottom: 8 }}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={loading}
              onClick={handleSend}
            >
              发送
            </Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
