/**
 * Online Examination System - Node.js Express + MongoDB
 * 
 * Features:
 * - Admin and student authentication
 * - Admin: manage exams, questions, view results
 * - Student: register/login, take timed exams, view results
 * 
 * Run: npm install && npm start
 */

const express = require('express');
const mongoose = require('mongoose');
const session = require('express-session');
const MongoStore = require('connect-mongo');
const path = require('path');
require('dotenv').config();

const { User, Exam, Question, Result, ExamSession } = require('./models');

const app = express();
const PORT = process.env.PORT || 3000;

// MongoDB Connection
const MONGODB_URI = process.env.MONGODB_URI || 'mongodb://localhost:27017/exam_system';

mongoose.connect(MONGODB_URI)
  .then(() => {
    console.log('✅ Connected to MongoDB');
    seedAdminUser();
  })
  .catch(err => console.error('❌ MongoDB connection error:', err));

// Seed admin user if none exists
async function seedAdminUser() {
  try {
    const adminExists = await User.findOne({ role: 'admin' });
    if (!adminExists) {
      const admin = new User({
        username: 'admin',
        password: 'admin123',
        role: 'admin'
      });
      await admin.save();
      console.log('✅ Created default admin user: username=admin, password=admin123');
    }
  } catch (error) {
    console.error('Error seeding admin:', error);
  }
}

// Middleware
app.use(express.urlencoded({ extended: true }));
app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));

// Session configuration
app.use(session({
  secret: process.env.SESSION_SECRET || 'your-secret-key-change-in-production',
  resave: false,
  saveUninitialized: false,
  store: MongoStore.create({ 
    mongoUrl: MONGODB_URI,
    touchAfter: 24 * 3600 
  }),
  cookie: {
    maxAge: 1000 * 60 * 60 * 24, // 24 hours
    httpOnly: true
  }
}));

// View engine setup
app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));

// Make user and flash messages available to all templates
app.use((req, res, next) => {
  res.locals.user = req.session.user || null;
  res.locals.role = req.session.role || null;
  res.locals.flash = req.session.flash || {};
  delete req.session.flash;
  next();
});

// Helper function for flash messages
function flash(req, category, message) {
  if (!req.session.flash) req.session.flash = {};
  req.session.flash[category] = message;
}

// Middleware to check authentication
function requireLogin(req, res, next) {
  if (!req.session.userId) {
    flash(req, 'warning', 'Please log in to continue.');
    return res.redirect('/login');
  }
  next();
}

function requireRole(role) {
  return (req, res, next) => {
    if (!req.session.userId) {
      flash(req, 'warning', 'Please log in to continue.');
      return res.redirect('/login');
    }
    if (req.session.role !== role) {
      flash(req, 'danger', 'You are not authorized to access this page.');
      return res.redirect(req.session.role === 'admin' ? '/admin/dashboard' : '/student/dashboard');
    }
    next();
  };
}

// ==================== PUBLIC ROUTES ====================

// Homepage
app.get('/', (req, res) => {
  if (req.session.role === 'admin') {
    return res.redirect('/admin/dashboard');
  } else if (req.session.role === 'student') {
    return res.redirect('/student/dashboard');
  }
  res.render('index');
});

// Login
app.get('/login', (req, res) => {
  res.render('login');
});

app.post('/login', async (req, res) => {
  try {
    const { username, password } = req.body;
    const user = await User.findOne({ username });
    
    if (user && await user.comparePassword(password)) {
      req.session.userId = user._id;
      req.session.role = user.role;
      req.session.user = { username: user.username, role: user.role };
      flash(req, 'success', 'Logged in successfully.');
      
      if (user.role === 'admin') {
        return res.redirect('/admin/dashboard');
      } else {
        return res.redirect('/student/dashboard');
      }
    } else {
      flash(req, 'danger', 'Invalid username or password.');
      res.redirect('/login');
    }
  } catch (error) {
    console.error('Login error:', error);
    flash(req, 'danger', 'An error occurred during login.');
    res.redirect('/login');
  }
});

// Registration (Students only)
app.get('/register', (req, res) => {
  res.render('register');
});

app.post('/register', async (req, res) => {
  try {
    const { username, password, confirm_password } = req.body;
    
    if (!username || !password) {
      flash(req, 'warning', 'Username and password are required.');
      return res.redirect('/register');
    }
    
    if (password !== confirm_password) {
      flash(req, 'warning', 'Passwords do not match.');
      return res.redirect('/register');
    }
    
    const existingUser = await User.findOne({ username });
    if (existingUser) {
      flash(req, 'danger', 'Username already taken. Please choose another.');
      return res.redirect('/register');
    }
    
    const newUser = new User({
      username,
      password,
      role: 'student'
    });
    
    await newUser.save();
    flash(req, 'success', 'Registration successful. You can now log in.');
    res.redirect('/login');
  } catch (error) {
    console.error('Registration error:', error);
    flash(req, 'danger', 'An error occurred during registration.');
    res.redirect('/register');
  }
});

// Logout
app.get('/logout', (req, res) => {
  req.session.destroy();
  res.redirect('/');
});

// ==================== ADMIN ROUTES ====================

// Admin Dashboard
app.get('/admin/dashboard', requireRole('admin'), async (req, res) => {
  try {
    const totalExams = await Exam.countDocuments();
    const totalStudents = await User.countDocuments({ role: 'student' });
    const totalResults = await Result.countDocuments();
    
    res.render('admin_dashboard', { totalExams, totalStudents, totalResults });
  } catch (error) {
    console.error('Admin dashboard error:', error);
    res.status(500).send('Server error');
  }
});

// List Exams
app.get('/admin/exams', requireRole('admin'), async (req, res) => {
  try {
    const exams = await Exam.find().sort({ createdAt: -1 });
    res.render('admin_exams', { exams });
  } catch (error) {
    console.error('List exams error:', error);
    res.status(500).send('Server error');
  }
});

// Create Exam
app.get('/admin/exams/create', requireRole('admin'), (req, res) => {
  res.render('admin_exam_form', { exam: null });
});

app.post('/admin/exams/create', requireRole('admin'), async (req, res) => {
  try {
    const { title, description, time_limit_minutes } = req.body;
    
    if (!title || !time_limit_minutes) {
      flash(req, 'warning', 'Title and time limit are required.');
      return res.redirect('/admin/exams/create');
    }
    
    const exam = new Exam({
      title,
      description: description || '',
      timeLimitMinutes: parseInt(time_limit_minutes),
      isActive: true
    });
    
    await exam.save();
    flash(req, 'success', 'Exam created successfully.');
    res.redirect('/admin/exams');
  } catch (error) {
    console.error('Create exam error:', error);
    flash(req, 'danger', 'An error occurred while creating the exam.');
    res.redirect('/admin/exams/create');
  }
});

// Edit Exam
app.get('/admin/exams/:id/edit', requireRole('admin'), async (req, res) => {
  try {
    const exam = await Exam.findById(req.params.id);
    if (!exam) {
      flash(req, 'danger', 'Exam not found.');
      return res.redirect('/admin/exams');
    }
    res.render('admin_exam_form', { exam });
  } catch (error) {
    console.error('Edit exam error:', error);
    res.status(500).send('Server error');
  }
});

app.post('/admin/exams/:id/edit', requireRole('admin'), async (req, res) => {
  try {
    const { title, description, time_limit_minutes, is_active } = req.body;
    
    if (!title || !time_limit_minutes) {
      flash(req, 'warning', 'Title and time limit are required.');
      return res.redirect(`/admin/exams/${req.params.id}/edit`);
    }
    
    await Exam.findByIdAndUpdate(req.params.id, {
      title,
      description: description || '',
      timeLimitMinutes: parseInt(time_limit_minutes),
      isActive: is_active === 'on'
    });
    
    flash(req, 'success', 'Exam updated successfully.');
    res.redirect('/admin/exams');
  } catch (error) {
    console.error('Update exam error:', error);
    flash(req, 'danger', 'An error occurred while updating the exam.');
    res.redirect('/admin/exams');
  }
});

// Delete Exam
app.post('/admin/exams/:id/delete', requireRole('admin'), async (req, res) => {
  try {
    await Question.deleteMany({ examId: req.params.id });
    await Exam.findByIdAndDelete(req.params.id);
    flash(req, 'info', 'Exam deleted.');
    res.redirect('/admin/exams');
  } catch (error) {
    console.error('Delete exam error:', error);
    flash(req, 'danger', 'An error occurred while deleting the exam.');
    res.redirect('/admin/exams');
  }
});

// Manage Questions
app.get('/admin/exams/:id/questions', requireRole('admin'), async (req, res) => {
  try {
    const exam = await Exam.findById(req.params.id);
    if (!exam) {
      flash(req, 'danger', 'Exam not found.');
      return res.redirect('/admin/exams');
    }
    
    const questions = await Question.find({ examId: req.params.id }).sort({ createdAt: 1 });
    res.render('admin_questions', { exam, questions });
  } catch (error) {
    console.error('Manage questions error:', error);
    res.status(500).send('Server error');
  }
});

app.post('/admin/exams/:id/questions', requireRole('admin'), async (req, res) => {
  try {
    const { question_text, option1, option2, option3, option4, correct_option } = req.body;
    
    if (!question_text || !option1 || !option2 || !option3 || !option4 || !correct_option) {
      flash(req, 'warning', 'Please provide question text, all options, and select the correct option.');
      return res.redirect(`/admin/exams/${req.params.id}/questions`);
    }
    
    const options = [
      { optionText: option1, isCorrect: correct_option === '1' },
      { optionText: option2, isCorrect: correct_option === '2' },
      { optionText: option3, isCorrect: correct_option === '3' },
      { optionText: option4, isCorrect: correct_option === '4' }
    ];
    
    const question = new Question({
      examId: req.params.id,
      questionText: question_text,
      options
    });
    
    await question.save();
    
    // Add question to exam's questions array
    await Exam.findByIdAndUpdate(req.params.id, {
      $push: { questions: question._id }
    });
    
    flash(req, 'success', 'Question added successfully.');
    res.redirect(`/admin/exams/${req.params.id}/questions`);
  } catch (error) {
    console.error('Add question error:', error);
    flash(req, 'danger', 'An error occurred while adding the question.');
    res.redirect(`/admin/exams/${req.params.id}/questions`);
  }
});

// Delete Question
app.post('/admin/questions/:id/delete', requireRole('admin'), async (req, res) => {
  try {
    const question = await Question.findById(req.params.id);
    if (!question) {
      flash(req, 'danger', 'Question not found.');
      return res.redirect('/admin/exams');
    }
    
    const examId = question.examId;
    
    // Remove question from exam's questions array
    await Exam.findByIdAndUpdate(examId, {
      $pull: { questions: req.params.id }
    });
    
    await Question.findByIdAndDelete(req.params.id);
    flash(req, 'info', 'Question deleted.');
    res.redirect(`/admin/exams/${examId}/questions`);
  } catch (error) {
    console.error('Delete question error:', error);
    flash(req, 'danger', 'An error occurred while deleting the question.');
    res.redirect('/admin/exams');
  }
});

// View All Results
app.get('/admin/results', requireRole('admin'), async (req, res) => {
  try {
    const results = await Result.find()
      .populate('studentId', 'username')
      .populate('examId', 'title')
      .sort({ submittedAt: -1 });
    
    res.render('admin_results', { results });
  } catch (error) {
    console.error('View results error:', error);
    res.status(500).send('Server error');
  }
});

// ==================== STUDENT ROUTES ====================

// Student Dashboard
app.get('/student/dashboard', requireRole('student'), async (req, res) => {
  try {
    const examsCount = await Exam.countDocuments({ isActive: true });
    const attemptsCount = await Result.countDocuments({ studentId: req.session.userId });
    
    res.render('student_dashboard', { examsCount, attemptsCount });
  } catch (error) {
    console.error('Student dashboard error:', error);
    res.status(500).send('Server error');
  }
});

// View Available Exams
app.get('/student/exams', requireRole('student'), async (req, res) => {
  try {
    const exams = await Exam.find({ isActive: true }).sort({ createdAt: -1 });
    res.render('student_exams', { exams });
  } catch (error) {
    console.error('View exams error:', error);
    res.status(500).send('Server error');
  }
});

// Attempt Exam
app.get('/student/exams/:id/attempt', requireRole('student'), async (req, res) => {
  try {
    const exam = await Exam.findById(req.params.id);
    if (!exam || !exam.isActive) {
      flash(req, 'danger', 'Exam not found or not available.');
      return res.redirect('/student/exams');
    }
    
    const questions = await Question.find({ examId: req.params.id }).sort({ createdAt: 1 });
    
    if (!questions.length) {
      flash(req, 'info', 'This exam does not have any questions yet.');
      return res.redirect('/student/exams');
    }
    
    // Get or create exam session
    let session = await ExamSession.findOne({
      studentId: req.session.userId,
      examId: req.params.id
    });
    
    if (!session) {
      session = new ExamSession({
        studentId: req.session.userId,
        examId: req.params.id
      });
      await session.save();
    }
    
    // Calculate remaining time
    const elapsed = (Date.now() - session.startTime.getTime()) / 1000;
    const totalSeconds = exam.timeLimitMinutes * 60;
    const remainingSeconds = Math.max(0, Math.floor(totalSeconds - elapsed));
    
    if (remainingSeconds <= 0) {
      flash(req, 'warning', 'Time for this exam has already expired.');
      return res.redirect('/student/exams');
    }
    
    res.render('student_exam_attempt', { exam, questions, remainingSeconds });
  } catch (error) {
    console.error('Attempt exam error:', error);
    res.status(500).send('Server error');
  }
});

// Submit Exam
app.post('/student/exams/:id/submit', requireRole('student'), async (req, res) => {
  try {
    const exam = await Exam.findById(req.params.id);
    if (!exam) {
      flash(req, 'danger', 'Exam not found.');
      return res.redirect('/student/exams');
    }
    
    const questions = await Question.find({ examId: req.params.id }).sort({ createdAt: 1 });
    
    if (!questions.length) {
      flash(req, 'warning', 'This exam has no questions.');
      return res.redirect('/student/exams');
    }
    
    // Evaluate answers
    let score = 0;
    const answers = [];
    
    for (const question of questions) {
      const selectedOptionIndex = parseInt(req.body[`question_${question._id}`]);
      let isCorrect = false;
      
      if (!isNaN(selectedOptionIndex) && selectedOptionIndex >= 0 && selectedOptionIndex < question.options.length) {
        isCorrect = question.options[selectedOptionIndex].isCorrect;
        if (isCorrect) score++;
      }
      
      answers.push({
        questionId: question._id,
        selectedOptionIndex: isNaN(selectedOptionIndex) ? null : selectedOptionIndex,
        isCorrect
      });
    }
    
    // Save result
    const result = new Result({
      studentId: req.session.userId,
      examId: req.params.id,
      score,
      totalQuestions: questions.length,
      answers
    });
    
    await result.save();
    
    // Delete exam session
    await ExamSession.deleteOne({
      studentId: req.session.userId,
      examId: req.params.id
    });
    
    flash(req, 'success', 'Exam submitted successfully.');
    res.redirect(`/student/results/${result._id}`);
  } catch (error) {
    console.error('Submit exam error:', error);
    flash(req, 'danger', 'An error occurred while submitting the exam.');
    res.redirect('/student/exams');
  }
});

// View Student Results
app.get('/student/results', requireRole('student'), async (req, res) => {
  try {
    const results = await Result.find({ studentId: req.session.userId })
      .populate('examId', 'title')
      .sort({ submittedAt: -1 });
    
    res.render('student_results', { results });
  } catch (error) {
    console.error('View student results error:', error);
    res.status(500).send('Server error');
  }
});

// View Specific Result
app.get('/student/results/:id', requireRole('student'), async (req, res) => {
  try {
    const result = await Result.findOne({
      _id: req.params.id,
      studentId: req.session.userId
    })
      .populate('examId', 'title')
      .populate('answers.questionId');
    
    if (!result) {
      flash(req, 'danger', 'Result not found.');
      return res.redirect('/student/results');
    }
    
    res.render('student_result', { result });
  } catch (error) {
    console.error('View result error:', error);
    res.status(500).send('Server error');
  }
});

// Start server
app.listen(PORT, () => {
  console.log(`🚀 Server running on http://localhost:${PORT}`);
});
