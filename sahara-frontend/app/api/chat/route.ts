import { GoogleGenerativeAI } from '@google/generative-ai';
import { NextRequest, NextResponse } from 'next/server';

const genAI = new GoogleGenerativeAI(process.env.GEMINI_API_KEY || '');

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const { messages, userFinancialData } = body;

    if (!messages || !Array.isArray(messages) || messages.length === 0) {
      return NextResponse.json({ error: 'Invalid messages format' }, { status: 400 });
    }

    if (!process.env.GEMINI_API_KEY) {
      console.error('GEMINI_API_KEY is not set');
      return NextResponse.json(
        { error: 'API key not configured. Please add GEMINI_API_KEY to .env.local' },
        { status: 500 }
      );
    }

    const systemPrompt = `You are SAHARA Tax AI, an expert tax consultant specializing in Pakistani tax law and financial planning.

YOUR EXPERTISE:
- Pakistani Income Tax Ordinance 2001
- FBR (Federal Board of Revenue) regulations
- Tax-saving strategies and legal deductions
- Financial planning and tax optimization
- Banking schemes with tax benefits

USER'S FINANCIAL CONTEXT:
${userFinancialData && userFinancialData.length > 0 
  ? `The user has uploaded ${userFinancialData.length} salary document(s):\n${userFinancialData.map((d: any) => `- ${d.month}: Salary PKR ${d.salary}, Employee: ${d.employeeName}`).join('\n')}`
  : "No financial documents uploaded yet."}

GUIDELINES:
1. Answer ONLY tax and finance-related questions
2. If asked non-tax questions, politely redirect to tax topics
3. Use the user's salary data for personalized advice
4. Suggest specific legal deductions and exemptions
5. Be clear, concise, and actionable
6. Cite relevant tax law sections when applicable

RESTRICTIONS:
- Do NOT provide medical or unrelated advice
- Do NOT encourage tax evasion (only legal optimization)`;

    console.log('Initializing Gemini model...');

    // Updated model - gemini-1.5-flash is deprecated
    const model = genAI.getGenerativeModel({ 
      model: "gemini-2.5-flash-lite",           // ← Best balance of speed & quality
      systemInstruction: systemPrompt,
    });

    const chatHistory = messages.slice(0, -1).map((msg: any) => ({
      role: msg.role === 'assistant' ? 'model' : 'user',
      parts: [{ text: msg.content }],
    }));

    const lastMessage = messages[messages.length - 1].content;

    console.log('Sending message to Gemini...');

    const chat = model.startChat({
      history: chatHistory,
    });

    const result = await chat.sendMessage(lastMessage);
    const response = result.response;
    const text = response.text();

    console.log('Gemini response received');

    return NextResponse.json({ 
      message: text || "I apologize, but I couldn't generate a response. Please try again."
    });

  } catch (error: any) {
    console.error('Chat API error:', error);
    
    return NextResponse.json(
      { 
        error: error.message || 'Failed to get response from AI',
        details: 'Please check your API key and model name.'
      },
      { status: 500 }
    );
  }
}